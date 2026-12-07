"""Espace boutique : clients, devis, stock et fournisseurs, prix de gros, sur mesure, messages, avis, partage et boost, rapports et exports."""
from decimal import Decimal
from urllib.parse import quote as urlquote

from django.contrib import messages as flash
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .. import commerce as K
from .. import constants as C
from ..access import can_write, shop_view
from ..models import Boost, LoyaltyMember, Message, Product, PurchaseOrder, Quote, Review, Supplier, Tailoring, Variant
from ..services import BnbError
from ..utils import dec, digits, fmt_money, phone9, to_int
from .shop import back, ctx


def _wa(phone):
    d = digits(phone)
    if len(d) == 9:
        d = '243' + d
    elif d.startswith('0') and len(d) == 10:
        d = '243' + d[1:]
    return f'https://wa.me/{d}' if len(d) >= 11 else ''


def _rows(P, n=10, price_key='p'):
    """Lignes d'un formulaire : v_1/q_1/p_1… → [(variant_id, qty, prix)]."""
    out = []
    for i in range(1, n + 1):
        vid, q = P.get(f'v_{i}'), P.get(f'q_{i}')
        if vid and to_int(q, 0) > 0:
            out.append((to_int(vid, 0), q, P.get(f'{price_key}_{i}') or None))
    return out


def _variants(shop):
    return list(Variant.objects.filter(product__shop=shop).select_related('product').order_by('product__name', 'position'))


# ---------------------------------------------------------------- clients

@shop_view('clients')
def clients(request, shop):
    q = request.GET.get('q', '').strip().lower()
    book = {}

    def add(name, phone, amount, when, src):
        k = phone9(phone)
        if len(k) < 9:
            return
        c = book.setdefault(k, {'name': name, 'phone': phone, 'n': 0, 'total': Decimal('0'), 'last': when, 'src': set()})
        c['n'] += 1
        c['total'] += amount or 0
        c['src'].add(src)
        if when and (not c['last'] or when > c['last']):
            c['last'], c['name'] = when, name or c['name']

    for o in shop.orders.exclude(status='annulee').only('customer_name', 'customer_phone', 'total', 'created'):
        add(o.customer_name, o.customer_phone, o.total, o.created, 'Market')
    for s in shop.sales.exclude(phone='').only('client', 'phone', 'total', 'created'):
        add(s.client or 'Client', s.phone, s.total, s.created, 'Caisse')
    pts = {m.phone9: m.points for m in LoyaltyMember.objects.filter(account=shop.account)}
    rows = sorted(book.values(), key=lambda c: c['last'] or timezone.now(), reverse=True)
    for c in rows:
        c['points'], c['wa'] = pts.get(phone9(c['phone'])), _wa(c['phone'])
    if q:
        rows = [c for c in rows if q in c['name'].lower() or q in digits(c['phone'])]
    return render(request, 'bnb/shop/clients.html', ctx(request, shop, rows=rows, q=q, total=len(book)))


# ---------------------------------------------------------------- prix de gros

@shop_view('gros')
def gros(request, shop):
    if request.method == 'POST' and can_write(request, shop):
        p = get_object_or_404(Product, pk=request.POST.get('id'), shop=shop)
        mn = to_int(request.POST.get('gros_min'), 0)
        price = dec(request.POST.get('gros_price'), None) if request.POST.get('gros_price') else None
        pct = dec(request.POST.get('gros_pct'), None) if request.POST.get('gros_pct') else None
        if mn and not (price or pct):
            flash.error(request, f'{p.name} : indiquez un prix de gros ou une remise en %.')
        elif price is not None and price >= p.price:
            flash.error(request, f'{p.name} : le prix de gros doit être inférieur au prix normal ({fmt_money(p.price)}).')
        elif pct is not None and not (0 < pct < 90):
            flash.error(request, f'{p.name} : remise entre 1 et 89 %.')
        else:
            p.gros_min = mn or None
            p.gros_price, p.gros_pct = (price, None) if price is not None else (None, pct)
            if not mn:
                p.gros_price = p.gros_pct = None
            p.save(update_fields=['gros_min', 'gros_price', 'gros_pct'])
            flash.success(request, f'{p.name} : ' + (f'prix de gros dès {mn} {p.unit or "pièces"}.' if mn else 'prix de gros retiré.'))
        return back(request, 'gros')
    prods = shop.products.order_by('name')
    return render(request, 'bnb/shop/gros.html', ctx(request, shop, prods=prods, n_on=sum(1 for p in prods if p.gros_min)))


# ---------------------------------------------------------------- devis

@shop_view('devis')
def devis(request, shop):
    if request.method == 'POST' and can_write(request, shop):
        P, act = request.POST, request.POST.get('act')
        try:
            if act == 'create':
                q = K.quote_create(shop, P, _rows(P), request.user)
                flash.success(request, f'Devis {q.num} créé : {fmt_money(q.total)}.')
                return redirect(reverse('bnb:shop_module', args=['devis']) + f'?id={q.id}')
            q = get_object_or_404(Quote, pk=P.get('id'), shop=shop)
            if act in ('accepte', 'refuse', 'en_attente'):
                K.quote_status(q, act)
                flash.success(request, f'{q.num} : {dict(C.QUOTE_STATUS)[act].lower()}.')
            elif act == 'convert':
                sale = K.quote_convert(q, P.get('pay', 'especes'), request.user)
                flash.success(request, f'{q.num} converti en vente : {fmt_money(sale.total)}. Stock mis à jour.')
                return redirect('bnb:shop_receipt', sid=sale.id)
        except BnbError as e:
            flash.error(request, str(e))
        return redirect(request.get_full_path())
    sel = Quote.objects.filter(pk=request.GET.get('id'), shop=shop).prefetch_related('lines').first() if request.GET.get('id') else None
    if sel and request.GET.get('imprimer') == '1':
        return render(request, 'bnb/shop/devis_print.html', {'q': sel, 'shop': shop})
    f = request.GET.get('f', '')
    qs = shop.quotes.prefetch_related('lines').order_by('-created')
    quotes = [q for q in qs if not f or q.state == f]
    return render(request, 'bnb/shop/devis.html', ctx(request, shop, quotes=quotes, sel=sel, f=f, variants=_variants(shop), rng=range(1, 9),
                                                    qstatus=C.QUOTE_STATUS, qclass=C.QUOTE_CLASS, pos_pay=C.POS_PAY,
                                                    pending=sum(q.total for q in qs if q.state == 'en_attente'), new=request.GET.get('new') == '1'))


# ---------------------------------------------------------------- stock et fournisseurs

@shop_view('appro')
def appro(request, shop):
    if request.method == 'POST' and can_write(request, shop):
        P, act = request.POST, request.POST.get('act')
        try:
            if act == 'supplier':
                sup = get_object_or_404(Supplier, pk=P.get('id'), shop=shop) if P.get('id') else None
                sup = K.supplier_save(shop, P, sup)
                flash.success(request, f'Fournisseur {sup.name} enregistré.')
            elif act == 'po':
                po = K.po_create(shop, Supplier.objects.filter(pk=P.get('supplier'), shop=shop).first(), _rows(P, price_key='k'), P.get('note', ''),
                                 request.user)
                flash.success(request, f'Bon de commande {po.num} envoyé : {fmt_money(po.total)}.')
            elif act in ('receive', 'cancel'):
                po = get_object_or_404(PurchaseOrder, pk=P.get('id'), shop=shop)
                if act == 'cancel':
                    K.po_cancel(po)
                    flash.success(request, f'{po.num} annulé.')
                else:
                    n = K.po_receive(po, {ln.pk: P.get(f'r_{ln.pk}') for ln in po.lines.all()}, request.user)
                    flash.success(request, f'{po.num} reçu : {n} unité(s) ajoutée(s) au stock.')
        except BnbError as e:
            flash.error(request, str(e))
        return redirect(request.get_full_path())
    vs = _variants(shop)
    low = [v for v in vs if v.qty <= v.product.min_stock]
    val_sale = sum(((v.price if v.price is not None else v.product.price) * max(0, v.qty) for v in vs), Decimal('0'))
    val_cost = sum(((v.cost or 0) * max(0, v.qty) for v in vs), Decimal('0'))
    no_cost = sum(1 for v in vs if v.qty > 0 and not v.cost)
    sups = list(shop.suppliers.annotate(n=Count('purchases')))
    edit = Supplier.objects.filter(pk=request.GET.get('fournisseur'), shop=shop).first() if request.GET.get('fournisseur') else None
    pos = shop.purchases.select_related('supplier').prefetch_related('lines')
    return render(request, 'bnb/shop/appro.html', ctx(request, shop, variants=vs, low=low, val_sale=val_sale, val_cost=val_cost, no_cost=no_cost,
                                                    sups=sups, edit=edit, pos=pos, rng=range(1, 9), communes=C.COMMUNES, poclass=C.PO_CLASS,
                                                    postatus=dict(C.PO_STATUS), new=request.GET.get('new') == '1'))


# ---------------------------------------------------------------- sur mesure

@shop_view('surmesure')
def surmesure(request, shop):
    if request.method == 'POST' and can_write(request, shop):
        P, act = request.POST, request.POST.get('act')
        try:
            if act == 'save':
                t = get_object_or_404(Tailoring, pk=P.get('id'), shop=shop) if P.get('id') else None
                t = K.tailoring_save(shop, P, t)
                flash.success(request, f'Commande sur mesure de {t.client} enregistrée.')
            elif act == 'next':
                t = get_object_or_404(Tailoring, pk=P.get('id'), shop=shop)
                t = K.tailoring_step(t, P.get('pay', 'especes'), request.user)
                flash.success(request, f'{t.client} · {t.garment} : {t.get_status_display().lower()}.'
                              + (' La vente est enregistrée en caisse.' if t.status == 'livree' else ''))
        except BnbError as e:
            flash.error(request, str(e))
        return back(request, 'surmesure')
    items = list(shop.tailorings.all())
    edit = next((t for t in items if t.id == request.GET.get('id')), None)
    active = [t for t in items if t.status != 'livree']
    done = sorted([t for t in items if t.status == 'livree'], key=lambda t: t.delivered_at or t.created, reverse=True)[:15]
    nxt = dict(zip([k for k, _ in C.TAILOR_STATUS], [n for _, n in C.TAILOR_STATUS][1:] + ['']))
    for t in active:
        t.wa, t.next_name = _wa(t.phone), nxt.get(t.status, '')
    return render(request, 'bnb/shop/surmesure.html', ctx(request, shop, active=active, done=done, edit=edit, mkeys=C.MKEYS, tclass=C.TAILOR_CLASS,
                                                        pos_pay=C.POS_PAY, new=request.GET.get('new') == '1' or edit is not None,
                                                        dues=sum(t.balance for t in active)))


# ---------------------------------------------------------------- messages clients

@shop_view('messages')
def messages_view(request, shop):
    if request.method == 'POST' and can_write(request, shop):
        try:
            K.reply(shop, request.POST.get('t', ''), request.POST.get('text', ''), request.user)
            flash.success(request, 'Réponse envoyée : le client la reçoit par SMS ou WhatsApp et la voit dans son suivi.')
        except BnbError as e:
            flash.error(request, str(e))
        return redirect(reverse('bnb:shop_module', args=['messages']) + '?t=' + urlquote(request.POST.get('t', '')))
    msgs = list(shop.messages.select_related('product').order_by('created'))
    threads = {}
    for m in msgs:
        t = threads.setdefault(m.thread, {'key': m.thread, 'name': m.cname, 'phone': m.cphone, 'last': m, 'unread': 0, 'product': None})
        t['last'] = m
        if m.product_id:
            t['product'] = m.product
        if m.sender == 'client' and not m.read:
            t['unread'] += 1
    rows = sorted(threads.values(), key=lambda t: t['last'].created, reverse=True)
    cur = request.GET.get('t') or (rows[0]['key'] if rows else '')
    conv = [m for m in msgs if m.thread == cur]
    if conv:
        Message.objects.filter(shop=shop, thread=cur, sender='client', read=False).update(read=True)
    return render(request, 'bnb/shop/messages.html', ctx(request, shop, rows=rows, cur=cur, conv=conv, th=threads.get(cur),
                                                       wa=_wa(threads[cur]['phone']) if cur in threads else ''))


# ---------------------------------------------------------------- avis

@shop_view('avis')
def avis(request, shop):
    if request.method == 'POST' and can_write(request, shop):
        r = get_object_or_404(Review, pk=request.POST.get('id'), shop=shop)
        K.review_reply(r, request.POST.get('reply', ''))
        flash.success(request, 'Réponse publiée sous l’avis.' if r.reply else 'Réponse retirée.')
        return back(request, 'avis')
    revs = list(shop.reviews.select_related('order').prefetch_related('products'))
    avg, n = K.rating(shop.reviews.all())
    dist = [(s, sum(1 for r in revs if r.stars == s and not r.hidden)) for s in (5, 4, 3, 2, 1)]
    return render(request, 'bnb/shop/avis.html', ctx(request, shop, revs=revs, avg=avg, n=n, dist=dist,
                                                   todo=sum(1 for r in revs if not r.reply and not r.hidden)))


# ---------------------------------------------------------------- partage et boost

@shop_view('boost')
def boost(request, shop):
    acct = shop.account
    if request.method == 'POST' and can_write(request, shop):
        P, act = request.POST, request.POST.get('act')
        try:
            if act == 'request':
                b = K.boost_request(shop, P.get('target') if P.get('target') != 'shop' else None, P.get('pack'), P.getlist('nets'), request.user)
                flash.success(request, f'Boost demandé ({b.pack_name}, {b.days} jours) : l’équipe BNB le lance sous 24 h.')
            elif act == 'cancel':
                K.boost_cancel(get_object_or_404(Boost, pk=P.get('id'), shop=shop))
                flash.success(request, 'Demande de boost annulée.')
        except BnbError as e:
            flash.error(request, str(e))
        return back(request, 'boost')
    base = request.build_absolute_uri('/')[:-1]
    shop_url = base + reverse('bnb:vitrine', args=[shop.id])
    prods = list(shop.products.filter(published=True, blocked=False).order_by('-created')[:30])
    for p in prods:
        p.url = base + reverse('bnb:product', args=[p.id])
        txt = f'{p.name} à {fmt_money(p.price)} chez {shop.name} ({shop.commune}). Commandez sur Boutique nde Biso : {p.url}'
        p.wa_share = 'https://wa.me/?text=' + urlquote(txt)
        p.fb_share = 'https://www.facebook.com/sharer/sharer.php?u=' + urlquote(p.url)
    stxt = f'Découvrez {shop.name} ({shop.type_name.lower()}, {shop.commune}) sur Boutique nde Biso : {shop_url}'
    quota, used = K.boost_quota(acct), K.boosts_used(acct)
    return render(request, 'bnb/shop/boost.html', ctx(request, shop, shop_url=shop_url, shop_wa='https://wa.me/?text=' + urlquote(stxt),
                                                    shop_fb='https://www.facebook.com/sharer/sharer.php?u=' + urlquote(shop_url), prods=prods,
                                                    quota=quota, used=used, left=max(0, quota - used), packs=C.BOOST_PACKS, nets=C.BOOST_NETWORKS,
                                                    boosts=shop.boosts.select_related('product'), bclass=C.BOOST_CLASS, bstatus=dict(C.BOOST_STATUS)))


# ---------------------------------------------------------------- rapports

@shop_view('rapports')
def rapports(request, shop):
    from .. import exports as X
    from .. import reports as R
    from ..services import audit
    G, u = request.GET, request.user
    owner = u.role == 'proprietaire'
    allowed = list(u.shops_allowed())
    multi = owner and len(allowed) > 1
    every = multi and G.get('etab') == 'tous'
    shops = allowed if every else [shop]
    # export complet des données : propriétaire, tous les forfaits (vos données vous appartiennent)
    if G.get('donnees') in ('xlsx', 'zip'):
        if not owner:
            flash.error(request, 'Seul le propriétaire exporte toutes les données du compte.')
            return back(request, 'rapports')
        fmt = G['donnees']
        audit(u, 'Export complet des données', ', '.join(s.name for s in shops), 'Classeur Excel' if fmt == 'xlsx' else 'Archive ZIP (CSV)')
        title = f'Données de {shop.account.name}' + ('' if every else f' · {shop.name}')
        meta = [('Compte', shop.account.name, 'text'), ('Établissements', ', '.join(s.name for s in shops), 'text')]
        return X.tables_response(R.shop_tables(shops), fmt, f'bnb-{X.slug(shop.account.name if every else shop.name)}-donnees-{timezone.localdate().isoformat()}',
                                 title, meta)
    if request.method == 'POST' and request.POST.get('act') == 'resume':
        f = request.POST.get('freq', '')
        if f in dict(C.REPORT_FREQ):
            shop.report_freq = f
            shop.save(update_fields=['report_freq'])
            flash.success(request, 'Résumé désactivé.' if not f else f'Résumé envoyé {dict(C.REPORT_FREQ)[f].lower()} au {shop.phone}.')
        return back(request, 'rapports')
    if (request.module or {}).get('locked'):
        return render(request, 'bnb/shop/rapports.html', ctx(request, shop, locked=True))
    key = G.get('r') if G.get('r') in dict((k, n) for k, n, _ in R.SHOP_REPORTS) else 'ventes'
    p = R.period(G)
    rep = R.shop_report(key, shops, p)
    fmt = G.get('format')
    if fmt in ('csv', 'xlsx', 'pdf'):
        return X.report_response(rep, fmt, org=f'{shop.account.name} · Boutique nde Biso')
    base = p.qs() + ('&etab=tous' if every else '')
    return render(request, 'bnb/shop/rapports.html', ctx(request, shop, rep=rep, tabs=R.SHOP_REPORTS, key=key, periods=R.PERIODS, p=p,
                                                       base=base, multi=multi, every=every, chart=R.chart_bars(rep), shown=rep.rows[:300],
                                                       more=max(0, len(rep.rows) - 300), freqs=C.REPORT_FREQ, owner=owner))

