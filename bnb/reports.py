"""Rapports de BNB. Chaque rapport est calculé une seule fois et sert à la page, au CSV, au classeur Excel et au PDF.

Colonnes typées : text, int, money, pct (valeur en %), date, datetime, hours.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db.models import Avg, Count, Sum
from django.utils import timezone

from . import constants as C
from .models import (Agent, Dispute, LoyaltyMember, Order, OrderItem, Product, PurchaseLine, Quote, Review, Sale, SaleItem, Shop,
                     ShopDocument, Supplier, TeamMember, Variant, WalletEntry, Warranty)
from .utils import digits

D0 = Decimal('0')
CAT_NAME = {c[0]: c[1] for c in C.ALLCATS if c[0]}


@dataclass
class Report:
    key: str
    title: str
    period: str = ''
    scope: str = ''
    intro: str = ''
    kpis: list = field(default_factory=list)      # [(libellé, valeur, genre, précision)]
    chart: dict = None                             # {'labels': [...], 'series': [(nom, classe, [valeurs])], 'kind': 'money'}
    cols: list = field(default_factory=list)       # [(libellé, genre)]
    rows: list = field(default_factory=list)
    total: list = None
    empty: str = 'Aucune donnée sur la période.'
    snapshot: bool = False                         # état à l'instant (stock) : la période ne s'applique pas


# ---------------------------------------------------------------- périodes

PERIODS = [('7j', '7 jours'), ('30j', '30 jours'), ('mois', 'Ce mois'), ('mois-1', 'Mois dernier'), ('90j', '90 jours'),
           ('annee', 'Cette année'), ('perso', 'Dates choisies')]


@dataclass
class Period:
    key: str
    start: date
    end: date  # inclus

    @property
    def since(self):
        return timezone.make_aware(datetime.combine(self.start, time.min))

    @property
    def until(self):
        return timezone.make_aware(datetime.combine(self.end + timedelta(days=1), time.min))

    @property
    def days(self):
        return (self.end - self.start).days + 1

    @property
    def label(self):
        f = '%d/%m/%Y'
        return f'du {self.start.strftime(f)} au {self.end.strftime(f)}' if self.start != self.end else f'le {self.start.strftime(f)}'

    def qs(self):
        return f'p={self.key}' + (f'&du={self.start.isoformat()}&au={self.end.isoformat()}' if self.key == 'perso' else '')


def _d(s):
    try:
        return date.fromisoformat((s or '').strip())
    except ValueError:
        return None


def period(get, default='30j'):
    today = timezone.localdate()
    k = get.get('p') or default
    if k == 'perso':
        a, b = _d(get.get('du')), _d(get.get('au'))
        if a and b:
            a, b = min(a, b), min(max(a, b), today)
            a = max(a, b - timedelta(days=366 * 3))
            return Period('perso', a, b)
        k = default
    if k == '7j':
        return Period(k, today - timedelta(days=6), today)
    if k == 'mois':
        return Period(k, today.replace(day=1), today)
    if k == 'mois-1':
        last = today.replace(day=1) - timedelta(days=1)
        return Period(k, last.replace(day=1), last)
    if k == '90j':
        return Period(k, today - timedelta(days=89), today)
    if k == 'annee':
        return Period(k, today.replace(month=1, day=1), today)
    return Period('30j', today - timedelta(days=29), today)


def buckets(p):
    """Jours, semaines ou mois selon la longueur de la période. Renvoie (fonction date → clé, [(clé, libellé)])."""
    if p.days <= 45:
        keys = [p.start + timedelta(days=i) for i in range(p.days)]
        return (lambda d: d), [(k, k.strftime('%d/%m')) for k in keys], 'jour'
    if p.days <= 200:
        first = p.start - timedelta(days=p.start.weekday())
        keys, k = [], first
        while k <= p.end:
            keys.append(k)
            k += timedelta(days=7)
        return (lambda d: d - timedelta(days=d.weekday())), [(k, 'sem. ' + k.strftime('%d/%m')) for k in keys], 'semaine'
    keys, y, m = [], p.start.year, p.start.month
    while date(y, m, 1) <= p.end:
        keys.append(date(y, m, 1))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    names = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.']
    return (lambda d: d.replace(day=1)), [(k, f'{names[k.month - 1]} {k.year % 100:02d}') for k in keys], 'mois'


def local_day(dt):
    return timezone.localtime(dt).date()


def pct(a, b):
    return float(a) / float(b) * 100 if b else 0.0


def avg(a, n):
    return (Decimal(a) / n).quantize(Decimal('0.01')) if n else D0


def scope_label(shops):
    return shops[0].name if len(shops) == 1 else f'{len(shops)} établissements'


# ---------------------------------------------------------------- Espace boutique

SHOP_REPORTS = [
    ('ventes', 'Ventes', 'Commandes du Market livrées et ventes en caisse.'),
    ('articles', 'Articles vendus', 'Quantités, chiffre d’affaires et marge par article (marge calculée avec le prix d’achat quand il est connu).'),
    ('stock', 'Stock', 'État du stock en ce moment : quantités, valeur au prix d’achat et au prix de vente, ruptures.'),
    ('commandes', 'Commandes en ligne', 'Toutes les commandes du Market passées sur la période, avec leur état.'),
    ('clients', 'Clients', 'Clients identifiés par leur téléphone (Market et caisse).'),
    ('portefeuille', 'Portefeuille Vippi', 'Mouvements du portefeuille : versements, commissions, abonnement, retraits.'),
    ('equipe', 'Équipe', 'Ventes en caisse par vendeur.'),
]


def _orders(shops, p):
    return Order.objects.filter(shop__in=shops, status='livree', delivered_at__gte=p.since, delivered_at__lt=p.until)


def _sales(shops, p):
    return Sale.objects.filter(shop__in=shops, created__gte=p.since, created__lt=p.until)


def r_ventes(shops, p):
    orders = list(_orders(shops, p).only('total', 'delivered_at'))
    sales = list(_sales(shops, p).only('total', 'created', 'pay'))
    key, labels, unit = buckets(p)
    per = defaultdict(lambda: [0, D0, 0, D0])
    for o in orders:
        x = per[key(local_day(o.delivered_at))]
        x[0] += 1
        x[1] += o.total
    for s in sales:
        x = per[key(local_day(s.created))]
        x[2] += 1
        x[3] += s.total
    rows = [[lab, per[k][0], per[k][1], per[k][2], per[k][3], per[k][1] + per[k][3]] for k, lab in labels]
    tm, tc = sum(r[2] for r in rows), sum(r[4] for r in rows)
    n = len(orders) + len(sales)
    return Report('ventes', 'Ventes', kpis=[
        ('Total des ventes', tm + tc, 'money', ''), ('Market (livré)', tm, 'money', f'{len(orders)} commande(s)'),
        ('Caisse', tc, 'money', f'{len(sales)} ticket(s)'), ('Panier moyen', avg(tm + tc, n), 'money', f'{n} vente(s)')],
        chart={'labels': [r[0] for r in rows], 'series': [('Market', 'rm', [r[2] for r in rows]), ('Caisse', 'rc', [r[4] for r in rows])], 'kind': 'money'},
        cols=[(unit.capitalize(), 'text'), ('Commandes livrées', 'int'), ('Market', 'money'), ('Tickets', 'int'), ('Caisse', 'money'), ('Total', 'money')],
        rows=rows, total=['Total', len(orders), tm, len(sales), tc, tm + tc])


def _costs(shops):
    """Prix d'achat connus par (article, taille, couleur)."""
    out = {}
    for v in Variant.objects.filter(product__shop__in=shops, cost__isnull=False).values('product_id', 'size', 'color', 'cost'):
        out[(v['product_id'], v['size'], v['color'])] = v['cost']
    return out


def r_articles(shops, p):
    costs = _costs(shops)
    agg = {}
    lines = list(OrderItem.objects.filter(order__in=_orders(shops, p)).values('product_id', 'product__ref', 'name', 'size', 'color', 'qty', 'unit_price'))
    lines += list(SaleItem.objects.filter(sale__in=_sales(shops, p)).values('product_id', 'product__ref', 'name', 'size', 'color', 'qty', 'unit_price'))
    for it in lines:
        k = it['product_id'] or it['name']
        a = agg.setdefault(k, {'name': it['name'], 'ref': it['product__ref'] or '', 'q': 0, 'ca': D0, 'cost': D0, 'known': True})
        a['q'] += it['qty']
        a['ca'] += it['unit_price'] * it['qty']
        c = costs.get((it['product_id'], it['size'], it['color']))
        if c is None:
            a['known'] = False
        else:
            a['cost'] += c * it['qty']
    tot = sum(a['ca'] for a in agg.values())
    rows = []
    for a in sorted(agg.values(), key=lambda a: a['ca'], reverse=True):
        rows.append([a['name'], a['ref'], a['q'], a['ca'], a['cost'] if a['known'] else None, a['ca'] - a['cost'] if a['known'] else None, pct(a['ca'], tot)])
    known = [r for r in rows if r[5] is not None]
    marge = sum(r[5] for r in known)
    top = rows[:8]
    return Report('articles', 'Articles vendus', kpis=[
        ('Chiffre d’affaires', tot, 'money', ''), ('Articles vendus', sum(r[2] for r in rows), 'int', f'{len(rows)} référence(s)'),
        ('Marge brute', marge, 'money', f'sur {len(known)} article(s) au prix d’achat connu'),
        ('Taux de marge', pct(marge, sum(r[3] for r in known)), 'pct', '')],
        chart={'labels': [r[0][:18] for r in top], 'series': [('Chiffre d’affaires', 'rm', [r[3] for r in top])], 'kind': 'money'} if top else None,
        cols=[('Article', 'text'), ('Référence', 'text'), ('Quantité', 'int'), ('Chiffre d’affaires', 'money'), ('Coût d’achat', 'money'),
              ('Marge', 'money'), ('Part du CA', 'pct')],
        rows=rows, total=['Total', '', sum(r[2] for r in rows), tot, None, marge if known else None, 100.0 if rows else 0.0])


def r_stock(shops, p):
    rows = []
    by_cat = defaultdict(lambda: D0)
    vs = Variant.objects.filter(product__shop__in=shops).select_related('product', 'product__shop').order_by('product__name', 'position')
    for v in vs:
        pr = v.product
        price = pr.vprice(v) or D0
        state = 'Rupture' if v.qty <= 0 else 'Sous le seuil' if v.qty <= pr.min_stock else 'OK'
        vc = (v.cost or D0) * max(v.qty, 0)
        vv = price * max(v.qty, 0)
        by_cat[CAT_NAME.get(pr.cat, pr.cat or 'Autre')] += vv
        row = [pr.name, pr.ref, v.size, v.color, pr.loc, v.qty, pr.min_stock, v.cost, price, vc, vv, state]
        if len(shops) > 1:
            row.insert(0, pr.shop.name)
        rows.append(row)
    i = 1 if len(shops) > 1 else 0
    cols = [('Article', 'text'), ('Référence', 'text'), ('Taille ou format', 'text'), ('Couleur', 'text'), ('Emplacement', 'text'), ('Quantité', 'int'),
            ('Seuil', 'int'), ('Prix d’achat', 'money'), ('Prix de vente', 'money'), ('Valeur au prix d’achat', 'money'), ('Valeur de vente', 'money'), ('État', 'text')]
    if len(shops) > 1:
        cols.insert(0, ('Établissement', 'text'))
    out = sum(1 for r in rows if r[11 + i] == 'Rupture')
    low = sum(1 for r in rows if r[11 + i] == 'Sous le seuil')
    cats = sorted(by_cat.items(), key=lambda x: x[1], reverse=True)[:8]
    total = [''] * len(cols)
    total[0] = 'Total'
    total[5 + i] = sum(max(r[5 + i], 0) for r in rows)
    total[9 + i] = sum(r[9 + i] for r in rows)
    total[10 + i] = sum(r[10 + i] for r in rows)
    return Report('stock', 'Stock', snapshot=True, kpis=[
        ('Valeur de vente', total[10 + i], 'money', f'{total[5 + i]} unité(s)'), ('Valeur au prix d’achat', total[9 + i], 'money', 'articles au prix d’achat connu'),
        ('En rupture', out, 'int', 'versions à zéro'), ('Sous le seuil', low, 'int', 'à réapprovisionner')],
        chart={'labels': [c[0] for c in cats], 'series': [('Valeur de vente', 'rm', [c[1] for c in cats])], 'kind': 'money'} if cats else None,
        cols=cols, rows=rows, total=total, empty='Aucun article en stock.')


def r_commandes(shops, p):
    qs = Order.objects.filter(shop__in=shops, created__gte=p.since, created__lt=p.until).select_related('agent', 'shop').order_by('-created')
    rows, delays = [], []
    status = dict(C.ORDER_STATUS)
    pays = dict(C.PAY_CHOICES)
    for o in qs:
        if o.delivered_at:
            delays.append((o.delivered_at - o.created).total_seconds() / 3600)
        row = [timezone.localtime(o.created), o.num, o.customer_name, o.customer_phone, o.customer_commune, pays.get(o.pay, o.pay),
               status.get(o.status, o.status), o.total, o.commission if o.status == 'livree' else None,
               timezone.localtime(o.delivered_at) if o.delivered_at else None, o.agent.name if o.agent else '']
        if len(shops) > 1:
            row.insert(1, o.shop.name)
        rows.append(row)
    n = len(rows)
    st = defaultdict(int)
    for o in qs:
        st[o.status] += 1
    cols = [('Date', 'datetime'), ('N°', 'text'), ('Client', 'text'), ('Téléphone', 'text'), ('Commune', 'text'), ('Paiement', 'text'), ('État', 'text'),
            ('Montant', 'money'), ('Commission BNB', 'money'), ('Livrée le', 'datetime'), ('Livreur', 'text')]
    if len(shops) > 1:
        cols.insert(1, ('Établissement', 'text'))
    return Report('commandes', 'Commandes en ligne', kpis=[
        ('Commandes', n, 'int', ''), ('Livrées', st['livree'], 'int', f'{pct(st["livree"], n):.0f} %' if n else ''),
        ('Annulées', st['annulee'], 'int', f'{pct(st["annulee"], n):.0f} %' if n else ''),
        ('Délai moyen de livraison', sum(delays) / len(delays) if delays else 0, 'hours', 'de la commande à la livraison')],
        chart={'labels': [status[k] for k, _ in C.ORDER_STATUS], 'series': [('Commandes', 'rm', [st[k] for k, _ in C.ORDER_STATUS])], 'kind': 'int'} if n else None,
        cols=cols, rows=rows)


def _client_rows(shops, p=None):
    acc = {}
    oq = Order.objects.filter(shop__in=shops, status='livree')
    sq = Sale.objects.filter(shop__in=shops).exclude(phone='')
    for o in oq.values('customer_name', 'customer_phone', 'customer_commune', 'total', 'delivered_at'):
        k = digits(o['customer_phone'])[-9:]
        if not k:
            continue
        a = acc.setdefault(k, {'name': o['customer_name'], 'phone': o['customer_phone'], 'commune': o['customer_commune'], 'all': [], 'ch': set()})
        a['all'].append((o['delivered_at'], o['total']))
        a['ch'].add('Market')
    for s in sq.values('client', 'phone', 'total', 'created'):
        k = digits(s['phone'])[-9:]
        if not k:
            continue
        a = acc.setdefault(k, {'name': s['client'] or 'Client', 'phone': s['phone'], 'commune': '', 'all': [], 'ch': set()})
        a['all'].append((s['created'], s['total']))
        a['ch'].add('Caisse')
    return acc


def r_clients(shops, p):
    acc = _client_rows(shops)
    rows = []
    new = 0
    for a in acc.values():
        inp = [(t, v) for t, v in a['all'] if t and p.since <= t < p.until]
        if not inp:
            continue
        first = min(t for t, _ in a['all'] if t)
        if first >= p.since:
            new += 1
        rows.append([a['name'], a['phone'], a['commune'], len(inp), sum(v for _, v in inp), timezone.localtime(first),
                     timezone.localtime(max(t for t, _ in inp)), ' et '.join(sorted(a['ch']))])
    rows.sort(key=lambda r: r[4], reverse=True)
    tot = sum(r[4] for r in rows)
    loyal = sum(1 for r in rows if r[3] >= 2)
    return Report('clients', 'Clients', kpis=[
        ('Clients', len(rows), 'int', 'ayant acheté sur la période'), ('Nouveaux clients', new, 'int', 'premier achat sur la période'),
        ('Clients fidèles', loyal, 'int', '2 achats ou plus'), ('Dépense moyenne', avg(tot, len(rows)), 'money', 'par client')],
        cols=[('Client', 'text'), ('Téléphone', 'text'), ('Commune', 'text'), ('Achats', 'int'), ('Montant', 'money'), ('Premier achat', 'datetime'),
              ('Dernier achat', 'datetime'), ('Canal', 'text')],
        rows=rows, total=['Total', '', '', sum(r[3] for r in rows), tot, None, None, ''], empty='Aucun client identifié sur la période.')


def r_portefeuille(shops, p):
    qs = WalletEntry.objects.filter(shop__in=shops, created__gte=p.since, created__lt=p.until).select_related('shop').order_by('created')
    sums = defaultdict(lambda: D0)
    rows = []
    for e in qs:
        if e.counted:
            sums[e.type] += e.amount
        row = [timezone.localtime(e.created), C.WALLET_TYPES.get(e.type, e.type), e.label, e.ref, e.amount, 'Exécuté' if e.status == 'execute' else e.status]
        if len(shops) > 1:
            row.insert(1, e.shop.name)
        rows.append(row)
    bal = sum((s.balance() for s in shops), D0)
    cols = [('Date', 'datetime'), ('Opération', 'text'), ('Libellé', 'text'), ('Référence', 'text'), ('Montant', 'money'), ('État', 'text')]
    if len(shops) > 1:
        cols.insert(1, ('Établissement', 'text'))
    total = [''] * len(cols)
    total[0] = 'Solde des mouvements'
    total[-2] = sum(sums.values(), D0)
    return Report('portefeuille', 'Portefeuille Vippi', kpis=[
        ('Versé par Vippi', sums['reversement'], 'money', 'ventes livrées, commission déduite'), ('Commissions BNB', -sums['commission'], 'money', ''),
        ('Abonnement', -sums['abonnement'], 'money', ''), ('Retraits', -sums['retrait'], 'money', ''), ('Solde actuel', bal, 'money', 'tous mouvements')],
        cols=cols, rows=rows, total=total, empty='Aucun mouvement sur la période.')


def r_equipe(shops, p):
    agg = {}
    for s in _sales(shops, p).select_related('seller').prefetch_related('items'):
        k = s.seller.label if s.seller else 'Sans vendeur'
        a = agg.setdefault(k, [k, 0, 0, D0, D0])
        a[1] += 1
        a[2] += sum(i.qty for i in s.items.all())
        a[3] += s.total
        a[4] += s.discount or D0
    rows = sorted(([a[0], a[1], a[2], a[3], avg(a[3], a[1]), a[4]] for a in agg.values()), key=lambda r: r[3], reverse=True)
    return Report('equipe', 'Équipe', kpis=[('Vendeurs actifs', len(rows), 'int', ''), ('Tickets', sum(r[1] for r in rows), 'int', ''),
                                           ('Ventes en caisse', sum(r[3] for r in rows), 'money', '')],
                  chart={'labels': [r[0] for r in rows[:8]], 'series': [('Ventes', 'rc', [r[3] for r in rows[:8]])], 'kind': 'money'} if rows else None,
                  cols=[('Vendeur', 'text'), ('Tickets', 'int'), ('Articles', 'int'), ('Montant', 'money'), ('Ticket moyen', 'money'), ('Remises', 'money')],
                  rows=rows, total=['Total', sum(r[1] for r in rows), sum(r[2] for r in rows), sum(r[3] for r in rows), None, sum(r[5] for r in rows)],
                  empty='Aucune vente en caisse sur la période.')


SHOP_FUNCS = {'ventes': r_ventes, 'articles': r_articles, 'stock': r_stock, 'commandes': r_commandes, 'clients': r_clients,
              'portefeuille': r_portefeuille, 'equipe': r_equipe}


def shop_report(key, shops, p):
    key = key if key in SHOP_FUNCS else 'ventes'
    r = SHOP_FUNCS[key](shops, p)
    r.period = 'Situation au ' + timezone.localtime().strftime('%d/%m/%Y à %H:%M') if r.snapshot else p.label
    r.scope = scope_label(shops)
    r.intro = dict((k, d) for k, _, d in SHOP_REPORTS)[key]
    return r


def chart_bars(rep):
    """Barres empilées du graphique d'un rapport (page HTML)."""
    from .exports import fmt
    ch = rep.chart
    if not ch or not ch['labels']:
        return None
    tot = [sum(float(s[2][i] or 0) for s in ch['series']) for i in range(len(ch['labels']))]
    mx = max(tot + [0.0]) or 1.0
    bars = []
    for i, lab in enumerate(ch['labels']):
        segs = [{'c': s[1], 'h': float(s[2][i] or 0) / mx * 100} for s in ch['series']]
        tip = lab + ' : ' + ', '.join(f'{s[0]} {fmt(s[2][i] or 0, ch["kind"])}' for s in ch['series'])
        bars.append({'lab': lab, 'segs': segs, 'tip': tip})
    step = max(1, -(-len(bars) // 16))
    for i, b in enumerate(bars):
        b['show'] = i % step == 0
    return {'bars': bars, 'series': [(s[0], s[1]) for s in ch['series']], 'max': fmt(mx, ch['kind']), 'wide': len(bars) <= 12}


# ---------------------------------------------------------------- Console BNB

CONSOLE_REPORTS = [
    ('activite', 'Activité', 'Commandes passées et ventes livrées sur toute la plateforme.'),
    ('revenus', 'Revenus BNB', 'Commissions sur les ventes livrées et abonnements, par boutique.'),
    ('boutiques', 'Boutiques', 'Chaque établissement : état, forfait, ventes, note, litiges.'),
    ('livraisons', 'Livraisons LivBNB', 'Missions et délais par livreur.'),
    ('communes', 'Communes', 'Commandes et volume par commune de livraison.'),
    ('litiges', 'Litiges', 'Réclamations des clients et décisions du support.'),
]


def c_activite(p):
    key, labels, unit = buckets(p)
    per = defaultdict(lambda: [0, 0, 0, D0, D0])
    for o in Order.objects.filter(created__gte=p.since, created__lt=p.until).values('status', 'created'):
        x = per[key(local_day(o['created']))]
        x[0] += 1
        if o['status'] == 'annulee':
            x[2] += 1
    for o in Order.objects.filter(status='livree', delivered_at__gte=p.since, delivered_at__lt=p.until).values('delivered_at', 'total', 'commission'):
        x = per[key(local_day(o['delivered_at']))]
        x[1] += 1
        x[3] += o['total']
        x[4] += o['commission'] or D0
    rows = [[lab] + per[k] for k, lab in labels]
    t = [sum(r[i] for r in rows) for i in range(1, 6)]
    shops = Order.objects.filter(status='livree', delivered_at__gte=p.since, delivered_at__lt=p.until).values('shop').distinct().count()
    return Report('activite', 'Activité', kpis=[
        ('Volume livré', t[3], 'money', f'{t[1]} commande(s) livrée(s)'), ('Commandes passées', t[0], 'int', f'{t[2]} annulée(s)'),
        ('Panier moyen', avg(t[3], t[1]), 'money', ''), ('Boutiques qui ont vendu', shops, 'int', '')],
        chart={'labels': [r[0] for r in rows], 'series': [('Volume livré', 'rm', [r[4] for r in rows])], 'kind': 'money'},
        cols=[(unit.capitalize(), 'text'), ('Commandes passées', 'int'), ('Livrées', 'int'), ('Annulées', 'int'), ('Volume livré', 'money'), ('Commissions', 'money')],
        rows=rows, total=['Total'] + t)


def c_revenus(p):
    com = defaultdict(lambda: D0)
    vol = defaultdict(lambda: D0)
    for o in Order.objects.filter(status='livree', delivered_at__gte=p.since, delivered_at__lt=p.until).values('shop_id', 'total', 'commission'):
        com[o['shop_id']] += o['commission'] or D0
        vol[o['shop_id']] += o['total']
    sub = defaultdict(lambda: D0)
    key, labels, unit = buckets(p)
    per = defaultdict(lambda: [D0, D0])
    for e in WalletEntry.objects.filter(type='abonnement', created__gte=p.since, created__lt=p.until).values('shop_id', 'amount', 'created'):
        sub[e['shop_id']] -= e['amount']
        per[key(local_day(e['created']))][1] -= e['amount']
    for o in Order.objects.filter(status='livree', delivered_at__gte=p.since, delivered_at__lt=p.until).values('delivered_at', 'commission'):
        per[key(local_day(o['delivered_at']))][0] += o['commission'] or D0
    rows = []
    for s in Shop.objects.filter(pk__in=set(com) | set(sub)).select_related('account__plan'):
        rows.append([s.name, s.account.plan.name, vol[s.id], com[s.id], sub[s.id], com[s.id] + sub[s.id]])
    rows.sort(key=lambda r: r[5], reverse=True)
    tc, ts = sum(com.values(), D0), sum(sub.values(), D0)
    return Report('revenus', 'Revenus BNB', kpis=[('Revenus totaux', tc + ts, 'money', ''), ('Commissions', tc, 'money', 'sur les ventes livrées'),
                                                 ('Abonnements', ts, 'money', ''), ('Boutiques payantes', len(rows), 'int', '')],
                  chart={'labels': [lab for _, lab in labels], 'series': [('Commissions', 'rm', [per[k][0] for k, _ in labels]),
                                                                          ('Abonnements', 'rc', [per[k][1] for k, _ in labels])], 'kind': 'money'},
                  cols=[('Boutique', 'text'), ('Forfait', 'text'), ('Ventes livrées', 'money'), ('Commissions', 'money'), ('Abonnements', 'money'), ('Total BNB', 'money')],
                  rows=rows, total=['Total', '', sum(vol.values(), D0), tc, ts, tc + ts])


def c_boutiques(p):
    rows = []
    stat = defaultdict(int)
    shops = Shop.objects.select_related('account__plan').order_by('name')
    n_o = {r['shop_id']: r['n'] for r in Order.objects.filter(created__gte=p.since, created__lt=p.until).values('shop_id').annotate(n=Count('id'))}
    vol = {r['shop_id']: r['v'] for r in Order.objects.filter(status='livree', delivered_at__gte=p.since, delivered_at__lt=p.until)
           .values('shop_id').annotate(v=Sum('total'))}
    n_p = {r['shop_id']: r['n'] for r in Product.objects.filter(published=True, blocked=False).values('shop_id').annotate(n=Count('id'))}
    notes = {r['shop_id']: r for r in Review.objects.filter(hidden=False).values('shop_id').annotate(a=Avg('stars'), n=Count('id'))}
    disp = {r['shop_id']: r['n'] for r in Dispute.objects.filter(created__gte=p.since, created__lt=p.until).values('shop_id').annotate(n=Count('id'))}
    docs = {r['account_id']: r['n'] for r in ShopDocument.objects.exclude(status='remplace').values('account_id').annotate(n=Count('id'))}
    for s in shops:
        st = s.state()
        stat[st['k']] += 1
        nt = notes.get(s.id)
        rows.append([s.name, s.account.name, s.type_name, s.commune, st['l'], s.account.plan.name, timezone.localtime(s.created), n_p.get(s.id, 0),
                     n_o.get(s.id, 0), vol.get(s.id) or D0, f'{nt["a"]:.1f}'.replace('.', ',') + f' ({nt["n"]})' if nt else '', disp.get(s.id, 0),
                     docs.get(s.account_id, 0)])
    return Report('boutiques', 'Boutiques', kpis=[('Actives', stat['active'] + stat['grace'], 'int', ''), ('En attente de validation', stat['attente'], 'int', ''),
                                                 ('Impayées ou suspendues', stat['lecture'] + stat['suspendue'], 'int', ''),
                                                 ('Nouvelles inscriptions', sum(1 for r in rows if r[6] >= p.since), 'int', 'sur la période')],
                  cols=[('Boutique', 'text'), ('Compte', 'text'), ('Type', 'text'), ('Commune', 'text'), ('État', 'text'), ('Forfait', 'text'), ('Inscrite le', 'datetime'),
                        ('Articles publiés', 'int'), ('Commandes', 'int'), ('Volume livré', 'money'), ('Note', 'text'), ('Litiges', 'int'), ('Documents', 'int')],
                  rows=rows, total=['Total', '', '', '', '', '', None, sum(r[7] for r in rows), sum(r[8] for r in rows), sum(r[9] for r in rows), None,
                                    sum(r[11] for r in rows), sum(r[12] for r in rows)])


def c_livraisons(p):
    agg = {}
    for o in Order.objects.filter(agent__isnull=False, created__gte=p.since, created__lt=p.until).select_related('agent'):
        a = agg.setdefault(o.agent_id, {'a': o.agent, 'n': 0, 'ok': 0, 'vol': D0, 'd': []})
        a['n'] += 1
        if o.status == 'livree':
            a['ok'] += 1
            a['vol'] += o.total
            if o.taken_at and o.delivered_at:
                a['d'].append((o.delivered_at - o.taken_at).total_seconds() / 60)
    veh = {k: v[0] for k, v in C.VEH.items()}
    rows = []
    for a in sorted(agg.values(), key=lambda x: x['ok'], reverse=True):
        ag = a['a']
        rows.append([ag.name, ag.phone, veh.get(ag.vehicle, ag.vehicle), ag.owner or 'BNB', a['n'], a['ok'], pct(a['ok'], a['n']),
                     sum(a['d']) / len(a['d']) if a['d'] else None, a['vol']])
    dl = [d for a in agg.values() for d in a['d']]
    return Report('livraisons', 'Livraisons LivBNB', kpis=[
        ('Missions', sum(r[4] for r in rows), 'int', ''), ('Livrées', sum(r[5] for r in rows), 'int', ''),
        ('Délai moyen', sum(dl) / len(dl) if dl else 0, 'minutes', 'de la prise du colis à la livraison'),
        ('Livreurs en activité', len(rows), 'int', f'sur {Agent.objects.count()}')],
        cols=[('Livreur', 'text'), ('Téléphone', 'text'), ('Véhicule', 'text'), ('Flotte', 'text'), ('Missions', 'int'), ('Livrées', 'int'),
              ('Réussite', 'pct'), ('Délai moyen (min)', 'num'), ('Volume livré', 'money')],
        rows=rows, total=['Total', '', '', '', sum(r[4] for r in rows), sum(r[5] for r in rows), None, None, sum(r[8] for r in rows)],
        empty='Aucune mission LivBNB sur la période.')


def c_communes(p):
    agg = defaultdict(lambda: [0, 0, D0])
    for o in Order.objects.filter(created__gte=p.since, created__lt=p.until).values('customer_commune', 'status', 'total'):
        a = agg[o['customer_commune'] or '—']
        a[0] += 1
        if o['status'] == 'livree':
            a[1] += 1
            a[2] += o['total']
    rows = sorted(([k, a[0], a[1], a[2], avg(a[2], a[1])] for k, a in agg.items()), key=lambda r: r[3], reverse=True)
    top = rows[:10]
    return Report('communes', 'Communes', kpis=[('Communes servies', len(rows), 'int', f'sur {len(C.COMMUNES)}'),
                                               ('Première commune', rows[0][0] if rows else '—', 'text', '')],
                  chart={'labels': [r[0] for r in top], 'series': [('Volume livré', 'rm', [r[3] for r in top])], 'kind': 'money'} if top else None,
                  cols=[('Commune', 'text'), ('Commandes', 'int'), ('Livrées', 'int'), ('Volume livré', 'money'), ('Panier moyen', 'money')],
                  rows=rows, total=['Total', sum(r[1] for r in rows), sum(r[2] for r in rows), sum(r[3] for r in rows), None])


def c_litiges(p):
    rows = []
    st = defaultdict(int)
    for d in Dispute.objects.filter(created__gte=p.since, created__lt=p.until).select_related('order', 'shop').order_by('-created'):
        st[d.status] += 1
        rows.append([timezone.localtime(d.created), d.order.num, d.shop.name, d.reason, d.status, d.resolution or '', d.refund or D0, d.decided_by,
                     timezone.localtime(d.closed_at) if d.closed_at else None])
    delivered = Order.objects.filter(status='livree', delivered_at__gte=p.since, delivered_at__lt=p.until).count()
    return Report('litiges', 'Litiges', kpis=[('Réclamations', len(rows), 'int', f'{pct(len(rows), delivered):.1f} % des commandes livrées'.replace('.', ',')),
                                             ('Ouvertes', st.get('ouvert', 0), 'int', ''), ('Remboursé par Vippi', sum(r[6] for r in rows), 'money', '')],
                  cols=[('Date', 'datetime'), ('Commande', 'text'), ('Boutique', 'text'), ('Motif', 'text'), ('État', 'text'), ('Décision', 'text'),
                        ('Remboursé', 'money'), ('Décidé par', 'text'), ('Clos le', 'datetime')],
                  rows=rows, total=['Total', '', '', '', '', '', sum(r[6] for r in rows), '', None], empty='Aucune réclamation sur la période.')


CONSOLE_FUNCS = {'activite': c_activite, 'revenus': c_revenus, 'boutiques': c_boutiques, 'livraisons': c_livraisons, 'communes': c_communes,
                 'litiges': c_litiges}


def console_report(key, p):
    key = key if key in CONSOLE_FUNCS else 'activite'
    r = CONSOLE_FUNCS[key](p)
    r.period, r.scope = p.label, 'Plateforme BNB'
    r.intro = dict((k, d) for k, _, d in CONSOLE_REPORTS)[key]
    return r


# ---------------------------------------------------------------- export complet des données

def shop_tables(shops):
    """Toutes les données d'un ou plusieurs établissements, en tableaux : [(nom, colonnes, lignes)]."""
    ids = [s.id for s in shops]
    acct_ids = {s.account_id for s in shops}
    T = []
    rows = []
    for v in Variant.objects.filter(product__shop_id__in=ids).select_related('product__shop').order_by('product__shop__name', 'product__name', 'position'):
        pr = v.product
        rows.append([pr.shop.name, pr.id, pr.ref, pr.name, pr.cat, pr.kind, pr.brand, pr.model, v.size, v.color, v.qty, v.price if v.price is not None else pr.vprice(v),
                     v.cost, pr.min_stock, pr.loc, 'oui' if pr.published else 'non', timezone.localtime(pr.created)])
    T.append(('Articles', [('Établissement', 'text'), ('Id', 'text'), ('Référence', 'text'), ('Article', 'text'), ('Catégorie', 'text'), ('Genre', 'text'),
                           ('Marque', 'text'), ('Modèle', 'text'), ('Taille ou format', 'text'), ('Couleur', 'text'), ('Quantité', 'int'), ('Prix', 'money'),
                           ('Prix d’achat', 'money'), ('Seuil', 'int'), ('Emplacement', 'text'), ('Publié', 'text'), ('Créé le', 'datetime')], rows))
    pos = dict(C.POS_PAY)
    rows = []
    for it in SaleItem.objects.filter(sale__shop_id__in=ids).select_related('sale__shop', 'sale__seller').order_by('sale__created'):
        s = it.sale
        rows.append([timezone.localtime(s.created), s.shop.name, s.id, s.seller.label if s.seller else '', pos.get(s.pay, s.pay), s.client, s.phone,
                     it.name, it.size, it.color, it.qty, it.unit_price, it.unit_price * it.qty, it.serials])
    T.append(('Ventes en caisse', [('Date', 'datetime'), ('Établissement', 'text'), ('Ticket', 'text'), ('Vendeur', 'text'), ('Paiement', 'text'),
                                   ('Client', 'text'), ('Téléphone', 'text'), ('Article', 'text'), ('Taille', 'text'), ('Couleur', 'text'), ('Quantité', 'int'),
                                   ('Prix unitaire', 'money'), ('Total', 'money'), ('N° de série', 'text')], rows))
    st, pays = dict(C.ORDER_STATUS), dict(C.PAY_CHOICES)
    rows = []
    for it in OrderItem.objects.filter(order__shop_id__in=ids).select_related('order__shop').order_by('order__created'):
        o = it.order
        rows.append([timezone.localtime(o.created), o.shop.name, o.num, st.get(o.status, o.status), o.customer_name, o.customer_phone, o.customer_commune,
                     o.customer_addr, pays.get(o.pay, o.pay), it.name, it.size, it.color, it.qty, it.unit_price, it.unit_price * it.qty, o.total, o.commission,
                     timezone.localtime(o.delivered_at) if o.delivered_at else None, it.serials])
    T.append(('Commandes', [('Date', 'datetime'), ('Établissement', 'text'), ('N°', 'text'), ('État', 'text'), ('Client', 'text'), ('Téléphone', 'text'),
                            ('Commune', 'text'), ('Adresse', 'text'), ('Paiement', 'text'), ('Article', 'text'), ('Taille', 'text'), ('Couleur', 'text'),
                            ('Quantité', 'int'), ('Prix unitaire', 'money'), ('Total ligne', 'money'), ('Total commande', 'money'), ('Commission BNB', 'money'),
                            ('Livrée le', 'datetime'), ('N° de série', 'text')], rows))
    rows = []
    for a in sorted(_client_rows(shops).values(), key=lambda a: -sum(v for _, v in a['all'])):
        ts = [t for t, _ in a['all'] if t]
        rows.append([a['name'], a['phone'], a['commune'], len(a['all']), sum(v for _, v in a['all']), timezone.localtime(min(ts)) if ts else None,
                     timezone.localtime(max(ts)) if ts else None, ' et '.join(sorted(a['ch']))])
    T.append(('Clients', [('Client', 'text'), ('Téléphone', 'text'), ('Commune', 'text'), ('Achats', 'int'), ('Montant', 'money'),
                          ('Premier achat', 'datetime'), ('Dernier achat', 'datetime'), ('Canal', 'text')], rows))
    rows = [[timezone.localtime(e.created), e.shop.name, C.WALLET_TYPES.get(e.type, e.type), e.label, e.ref, e.amount, e.status]
            for e in WalletEntry.objects.filter(shop_id__in=ids).select_related('shop').order_by('created')]
    T.append(('Portefeuille', [('Date', 'datetime'), ('Établissement', 'text'), ('Opération', 'text'), ('Libellé', 'text'), ('Référence', 'text'),
                               ('Montant', 'money'), ('État', 'text')], rows))
    rows = [[s.shop.name, s.name, s.phone, s.commune, s.delay, s.note] for s in Supplier.objects.filter(shop_id__in=ids).select_related('shop')]
    T.append(('Fournisseurs', [('Établissement', 'text'), ('Fournisseur', 'text'), ('Téléphone', 'text'), ('Commune', 'text'), ('Délai (jours)', 'int'),
                               ('Note', 'text')], rows))
    rows = [[timezone.localtime(l.po.created), l.po.shop.name, l.po.num, l.po.supplier.name if l.po.supplier else '', l.po.status, l.name, l.spec, l.qty,
             l.qty_received, l.cost, l.cost * l.qty] for l in PurchaseLine.objects.filter(po__shop_id__in=ids).select_related('po__shop', 'po__supplier')]
    T.append(('Bons de commande', [('Date', 'datetime'), ('Établissement', 'text'), ('N°', 'text'), ('Fournisseur', 'text'), ('État', 'text'), ('Article', 'text'),
                                   ('Détail', 'text'), ('Commandé', 'int'), ('Reçu', 'int'), ('Prix d’achat', 'money'), ('Total', 'money')], rows))
    rows = []
    for q in Quote.objects.filter(shop_id__in=ids).select_related('shop').prefetch_related('lines'):
        for l in q.lines.all():
            rows.append([timezone.localtime(q.created), q.shop.name, q.num, q.client, q.phone, q.status, q.valid_until, l.name, l.spec, l.qty, l.unit_price,
                         l.unit_price * l.qty, q.remise])
    T.append(('Devis', [('Date', 'datetime'), ('Établissement', 'text'), ('N°', 'text'), ('Client', 'text'), ('Téléphone', 'text'), ('État', 'text'),
                        ('Valable jusqu’au', 'date'), ('Article', 'text'), ('Détail', 'text'), ('Quantité', 'int'), ('Prix unitaire', 'money'),
                        ('Total ligne', 'money'), ('Remise (%)', 'num')], rows))
    rows = [[w.shop.name, w.name, w.variant, w.serial, w.client, w.phone, w.start, w.months, w.end] for w in Warranty.objects.filter(shop_id__in=ids).select_related('shop')]
    if rows:
        T.append(('Garanties', [('Établissement', 'text'), ('Appareil', 'text'), ('Version', 'text'), ('N° de série', 'text'), ('Client', 'text'),
                                ('Téléphone', 'text'), ('Début', 'date'), ('Mois', 'int'), ('Fin', 'date')], rows))
    rows = [[m.name, m.phone, m.points, m.earned, m.spent, m.visits, timezone.localtime(m.last_at) if m.last_at else None]
            for m in LoyaltyMember.objects.filter(account_id__in=acct_ids)]
    T.append(('Fidélité', [('Client', 'text'), ('Téléphone', 'text'), ('Points', 'int'), ('Gagnés', 'int'), ('Utilisés', 'int'), ('Passages', 'int'),
                           ('Dernier passage', 'datetime')], rows))
    rows = [[timezone.localtime(r.created), r.shop.name, r.name, r.stars, r.text, r.reply] for r in Review.objects.filter(shop_id__in=ids).select_related('shop')]
    T.append(('Avis', [('Date', 'datetime'), ('Établissement', 'text'), ('Client', 'text'), ('Note', 'int'), ('Avis', 'text'), ('Réponse', 'text')], rows))
    roles = dict(C.SHOP_ROLES)
    rows = [[t.shop.name, t.name, roles.get(t.role, t.role), t.phone, 'oui' if t.user_id else 'non'] for t in TeamMember.objects.filter(shop_id__in=ids).select_related('shop')]
    T.append(('Équipe', [('Établissement', 'text'), ('Nom', 'text'), ('Rôle', 'text'), ('Téléphone', 'text'), ('Accès', 'text')], rows))
    return T


def console_tables(user):
    """Export de la plateforme pour la Console (le journal d'audit et les comptes seulement pour le super-admin)."""
    from .models import Account, AuditLog, DemoRequest
    T = []
    rows = [[s.id, s.name, s.account.name, s.type_name, s.commune, s.phone, s.state()['l'], s.account.plan.name, timezone.localtime(s.created),
             timezone.localtime(s.account.paid_until)] for s in Shop.objects.select_related('account__plan')]
    T.append(('Boutiques', [('Id', 'text'), ('Boutique', 'text'), ('Compte', 'text'), ('Type', 'text'), ('Commune', 'text'), ('Téléphone', 'text'),
                            ('État', 'text'), ('Forfait', 'text'), ('Inscrite le', 'datetime'), ('Payé jusqu’au', 'datetime')], rows))
    st, pays = dict(C.ORDER_STATUS), dict(C.PAY_CHOICES)
    rows = [[timezone.localtime(o.created), o.num, o.shop.name, st.get(o.status, o.status), pays.get(o.pay, o.pay), o.customer_commune, o.total, o.commission,
             timezone.localtime(o.delivered_at) if o.delivered_at else None, o.agent.name if o.agent else '']
            for o in Order.objects.select_related('shop', 'agent').order_by('created')]
    T.append(('Commandes', [('Date', 'datetime'), ('N°', 'text'), ('Boutique', 'text'), ('État', 'text'), ('Paiement', 'text'), ('Commune', 'text'),
                            ('Montant', 'money'), ('Commission', 'money'), ('Livrée le', 'datetime'), ('Livreur', 'text')], rows))
    rows = [[timezone.localtime(e.created), e.shop.name, C.WALLET_TYPES.get(e.type, e.type), e.label, e.ref, e.amount, e.status]
            for e in WalletEntry.objects.select_related('shop').order_by('created')]
    T.append(('Portefeuilles', [('Date', 'datetime'), ('Boutique', 'text'), ('Opération', 'text'), ('Libellé', 'text'), ('Référence', 'text'),
                                ('Montant', 'money'), ('État', 'text')], rows))
    veh = {k: v[0] for k, v in C.VEH.items()}
    rows = [[a.name, a.phone, veh.get(a.vehicle, a.vehicle), a.commune, a.owner or 'BNB', a.status, timezone.localtime(a.created)] for a in Agent.objects.all()]
    T.append(('Livreurs', [('Livreur', 'text'), ('Téléphone', 'text'), ('Véhicule', 'text'), ('Commune', 'text'), ('Flotte', 'text'), ('État', 'text'),
                           ('Inscrit le', 'datetime')], rows))
    rows = [[timezone.localtime(d.created), d.order.num, d.shop.name, d.reason, d.status, d.resolution, d.refund, d.decided_by]
            for d in Dispute.objects.select_related('order', 'shop')]
    T.append(('Litiges', [('Date', 'datetime'), ('Commande', 'text'), ('Boutique', 'text'), ('Motif', 'text'), ('État', 'text'), ('Décision', 'text'),
                          ('Remboursé', 'money'), ('Décidé par', 'text')], rows))
    rows = [[timezone.localtime(d.created), d.name, d.phone, d.email, d.country, C.TYPES.get(d.type, {}).get('n', d.type), d.plan, d.status, d.note]
            for d in DemoRequest.objects.all()]
    T.append(('Demandes de démo', [('Date', 'datetime'), ('Nom', 'text'), ('Téléphone', 'text'), ('E-mail', 'text'), ('Pays', 'text'), ('Type', 'text'),
                                   ('Forfait', 'text'), ('État', 'text'), ('Note', 'text')], rows))
    if user.role == 'super':
        rows = [[a.name, a.owner, a.phone, a.plan.name, timezone.localtime(a.paid_until), a.shops.count()] for a in Account.objects.select_related('plan')]
        T.append(('Comptes', [('Compte', 'text'), ('Propriétaire', 'text'), ('Téléphone', 'text'), ('Forfait', 'text'), ('Payé jusqu’au', 'datetime'),
                              ('Établissements', 'int')], rows))
        rows = [[timezone.localtime(l.t), l.role, l.actor, l.action, l.target, l.detail] for l in AuditLog.objects.order_by('t')[:50000]]
        T.append(('Journal d’audit', [('Date', 'datetime'), ('Rôle', 'text'), ('Auteur', 'text'), ('Action', 'text'), ('Cible', 'text'), ('Détail', 'text')], rows))
    return T


# ---------------------------------------------------------------- résumé par SMS ou WhatsApp

def summary_text(shop, p):
    """Résumé court des ventes d'une période (commande bnb_resumes)."""
    from .utils import fmt_money
    r = r_ventes([shop], p)
    tot, mk, cs = r.kpis[0][1], r.kpis[1][1], r.kpis[2][1]
    n_o, n_s = r.total[1], r.total[3]
    when = 'hier' if p.days == 1 else f'du {p.start.strftime("%d/%m")} au {p.end.strftime("%d/%m")}'
    txt = f'{shop.name}, ventes {when} : {fmt_money(tot)} (Market {fmt_money(mk)}, {n_o} commande(s) ; caisse {fmt_money(cs)}, {n_s} ticket(s)).'
    top = r_articles([shop], p).rows[:1]
    if top:
        txt += f' Meilleur article : {top[0][0]} ({top[0][2]} vendu(s)).'
    out = Variant.objects.filter(product__shop=shop, qty__lte=0).count()
    if out:
        txt += f' {out} version(s) en rupture de stock.'
    waiting = shop.orders.filter(status='nouvelle').count()
    if waiting:
        txt += f' {waiting} commande(s) à confirmer.'
    return txt
