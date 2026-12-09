"""Reprise des données de l'ancienne version (export JSON de la Console, ou données de démonstration)."""
from datetime import datetime, timezone as dt_tz
from decimal import Decimal

from django.db import transaction
from django.contrib.auth.hashers import make_password
from django.utils import timezone

from . import constants as C
from .models import (Account, Agent, AuditLog, Boost, DemoRequest, Dispute, LegacyDoc, LoyaltyEvent, LoyaltyMember, Message, Order, OrderItem,
                     Plan, PlatformConfig, Product, PurchaseLine, PurchaseOrder, Quote, QuoteLine, Recovery, Report, Review, Sale, SaleItem, Shop,
                     Supplier, Tailoring, TeamMember, Transfer, TransferLine, User, Variant, WalletEntry)
from .utils import login_key, phone9

# collections de l'ancienne version reprises dans leurs écrans Django (ordre : les litiges avant les récupérations)
EXTRA = ('reviews', 'msgs', 'reports', 'disputes', 'recov', 'demos', 'suppliers', 'achats', 'devis', 'measures', 'boosts')
LEGACY = ()


def _d(v, default=None):
    try:
        return Decimal(str(v)) if v not in (None, '') else default
    except Exception:
        return default


class Loader:
    def __init__(self, shift_ms=0, password='Kin2026!demo'):
        self.shift = shift_ms
        self.password = password
        self.n = {}
        self.logins = []

    def ts(self, ms):
        if ms in (None, ''):
            return None
        try:
            return datetime.fromtimestamp((float(ms) + self.shift) / 1000, tz=dt_tz.utc)
        except (TypeError, ValueError):
            return None

    def count(self, k):
        self.n[k] = self.n.get(k, 0) + 1

    def user(self, login, **kw):
        key = login_key(login)
        if len(key) < 6 or User.objects.filter(username=key).exists():
            return None
        u = User.objects.create_user(username=key, password=self.password, **kw)
        self.logins.append((u.display_name, key, kw.get('role', '')))
        return u

    @transaction.atomic
    def load(self, cfg, cols):
        Plan.ensure_defaults()
        self.config(cfg or {})
        for a in cols.get('accounts', []):
            self.account(a)
        for s in cols.get('shops', []):
            self.shop(s)
        for t in cols.get('team', []):
            self.member(t)
        for a in cols.get('admins', []):
            self.admin(a)
        for p in cols.get('products', []):
            self.product(p)
        for a in cols.get('agents', []):
            self.agent(a)
        for o in cols.get('orders', []):
            self.order(o)
        for v in cols.get('sales', []):
            self.sale(v)
        for w in cols.get('wallet', []):
            self.wallet(w)
        for t in cols.get('transfers', []):
            self.transfer(t)
        for m in cols.get('loyalty', []):
            self.loyalty(m)
        for j in cols.get('audit', []):
            AuditLog.objects.create(t=self.ts(j.get('t')) or timezone.now(), role=j.get('role', '')[:20], actor=str(j.get('actor', ''))[:200],
                                    action=str(j.get('action', ''))[:160], target=str(j.get('target', ''))[:200], detail=str(j.get('detail', ''))[:400])
            self.count('audit')
        for col in EXTRA:
            for d in cols.get(col, []):
                try:
                    getattr(self, 'x_' + col)(d)
                except (KeyError, ValueError, TypeError):
                    LegacyDoc.objects.update_or_create(col=col, doc_id=str(d.get('id', ''))[:64], defaults={'data': d})
                    self.count('anciennes données')
        for col in LEGACY:
            for d in cols.get(col, []):
                if d.get('id'):
                    LegacyDoc.objects.update_or_create(col=col, doc_id=str(d['id'])[:64], defaults={'data': d})
                    self.count('anciennes données')
        return self.n

    # -------- écrans repris de l'ancienne version

    def _date(self, ms):
        t = self.ts(ms)
        return timezone.localtime(t).date() if t else None

    def _variant(self, pid, vi):
        return Variant.objects.filter(product_id=pid, position=int(vi or 0)).first() or Variant.objects.filter(product_id=pid).first()

    def x_reviews(self, d):
        shop = Shop.objects.get(pk=d['shopId'])
        r = Review.objects.create(id=d['id'], shop=shop, order=Order.objects.filter(pk=d.get('orderId')).first(), name=str(d.get('name', ''))[:160],
                                  stars=max(1, min(5, int(d.get('stars') or 5))), text=str(d.get('text', ''))[:1500], reply=str(d.get('reply', ''))[:1500],
                                  reply_at=self.ts(d.get('replyAt')), hidden=bool(d.get('hidden')), created=self.ts(d.get('created')) or timezone.now())
        r.products.set(Product.objects.filter(pk__in=d.get('pids') or []))
        self.count('avis')

    def x_msgs(self, d):
        shop = Shop.objects.get(pk=d['shopId'])
        Message.objects.create(id=d['id'], shop=shop, product=Product.objects.filter(pk=d.get('pid')).first(),
                               thread=Message.thread_key(shop.id, d.get('cphone', '')), cname=str(d.get('cname', ''))[:160], cphone=str(d.get('cphone', ''))[:40],
                               sender='shop' if d.get('from') == 'shop' else 'client', text=str(d.get('text', ''))[:1500], read=bool(d.get('read')),
                               created=self.ts(d.get('created')) or timezone.now())
        self.count('messages')

    def x_reports(self, d):
        p = Product.objects.get(pk=d['pid'])
        Report.objects.create(id=d['id'], product=p, shop=p.shop, reason=str(d.get('reason', 'Autre'))[:80], text=str(d.get('text', ''))[:1500],
                              phone=str(d.get('phone', ''))[:40], status=d.get('status') if d.get('status') in ('ouvert', 'traite', 'rejete') else 'ouvert',
                              created=self.ts(d.get('created')) or timezone.now())
        self.count('signalements')

    def x_disputes(self, d):
        o = Order.objects.get(pk=d['orderId'])
        Dispute.objects.create(id=d['id'], order=o, shop=o.shop, reason=str(d.get('reason', 'Autre'))[:80], text=str(d.get('text', ''))[:2000],
                               name=str(d.get('name', o.customer_name))[:160], phone=str(d.get('phone', o.customer_phone))[:40],
                               status='resolu' if d.get('status') == 'resolu' else 'ouvert', resolution=str(d.get('resolution', ''))[:12],
                               refund=_d(d.get('refund'), Decimal('0')), note=str(d.get('note', ''))[:500], closed_at=self.ts(d.get('closedAt')),
                               decided_by=str(d.get('by', ''))[:160], created=self.ts(d.get('created')) or timezone.now())
        self.count('litiges')

    def x_recov(self, d):
        shop = Shop.objects.get(pk=d['shopId'])
        Recovery.objects.create(id=d['id'], shop=shop, dispute=Dispute.objects.filter(pk=d.get('disputeId')).first(),
                                order=Order.objects.filter(pk=d.get('orderId')).first(), amount=_d(d.get('amount'), Decimal('0')),
                                recovered=_d(d.get('recovered'), Decimal('0')), status='solde' if d.get('status') in ('solde', 'termine') else 'en_cours',
                                created=self.ts(d.get('created')) or timezone.now())
        self.count('récupérations')

    def x_demos(self, d):
        DemoRequest.objects.create(id=d['id'], name=str(d.get('name', ''))[:160], email=str(d.get('email', ''))[:254], country=str(d.get('country', 'CD'))[:2],
                                   phone=str(d.get('phone', ''))[:40], type=str(d.get('type', 'detail'))[:20], size=str(d.get('size', '1'))[:6],
                                   plan=str(d.get('plan', 'essentiel'))[:20], status=d.get('status') if d.get('status') in dict(C.DEMO_STATUS) else 'nouvelle',
                                   note=str(d.get('note', ''))[:500], created=self.ts(d.get('created')) or timezone.now())
        self.count('demandes de démo')

    def x_suppliers(self, d):
        Supplier.objects.create(id=d['id'], shop=Shop.objects.get(pk=d['shopId']), name=str(d.get('name', ''))[:160], phone=str(d.get('phone', ''))[:40],
                                commune=str(d.get('commune', ''))[:60], delay=int(d.get('delay') or 2))
        self.count('fournisseurs')

    def x_achats(self, d):
        shop = Shop.objects.get(pk=d['shopId'])
        po = PurchaseOrder.objects.create(id=d['id'], num=str(d.get('num', ''))[:30] or d['id'], shop=shop, supplier=Supplier.objects.filter(pk=d.get('supplierId')).first(),
                                          status=d.get('status') if d.get('status') in dict(C.PO_STATUS) else 'envoye', created=self.ts(d.get('created')) or timezone.now(),
                                          received_at=self.ts(d.get('receivedAt')))
        for ln in d.get('lines') or []:
            v = self._variant(ln.get('pid'), ln.get('vi'))
            PurchaseLine.objects.create(po=po, variant=v, product=v.product if v else None, name=str(ln.get('name', ''))[:200], spec=str(ln.get('spec', ''))[:120],
                                        qty=int(ln.get('q') or 0), cost=_d(ln.get('k'), Decimal('0')), qty_received=int(ln.get('q') or 0) if po.status == 'recu' else 0)
        self.count('bons de commande')

    def x_devis(self, d):
        shop = Shop.objects.get(pk=d['shopId'])
        st = d.get('status') if d.get('status') in dict(C.QUOTE_STATUS) else 'en_attente'
        q = Quote.objects.create(id=d['id'], num=str(d.get('num', ''))[:30] or d['id'], shop=shop, client=str(d.get('client', ''))[:160], phone=str(d.get('phone', ''))[:40],
                                 site=str(d.get('site', ''))[:200], remise=_d(d.get('remise'), Decimal('0')), status=st,
                                 valid_until=self._date(d.get('validUntil')) or timezone.localdate(), created=self.ts(d.get('created')) or timezone.now())
        for ln in d.get('lines') or []:
            v = self._variant(ln.get('pid'), ln.get('vi'))
            QuoteLine.objects.create(quote=q, variant=v, product=v.product if v else None, name=str(ln.get('name', ''))[:200], spec=str(ln.get('spec', ''))[:120],
                                     unit=str(ln.get('unit', ''))[:20], qty=int(ln.get('q') or 1), unit_price=_d(ln.get('u'), Decimal('0')))
        self.count('devis')

    def x_measures(self, d):
        Tailoring.objects.create(id=d['id'], shop=Shop.objects.get(pk=d['shopId']), client=str(d.get('client', ''))[:160], phone=str(d.get('phone', ''))[:40],
                                 garment=str(d.get('garment', ''))[:200], measures={k: int((d.get('m') or {}).get(k) or 0) for k, _ in C.MKEYS},
                                 price=_d(d.get('price'), Decimal('0')), deposit=_d(d.get('deposit'), Decimal('0')), due=self._date(d.get('due')),
                                 status=d.get('status') if d.get('status') in dict(C.TAILOR_STATUS) else 'mesures', created=self.ts(d.get('created')) or timezone.now())
        self.count('sur mesure')

    def x_boosts(self, d):
        shop = Shop.objects.get(pk=d['shopId'])
        Boost.objects.create(id=d['id'], shop=shop, product=Product.objects.filter(pk=d.get('pid')).first() if d.get('target') != 'shop' else None,
                             pack=str(d.get('pack', 'w1'))[:6], days=int(d.get('days') or 7), networks=list(d.get('nets') or d.get('networks') or []),
                             status=d.get('status') if d.get('status') in dict(C.BOOST_STATUS) else 'demande', start=self.ts(d.get('start')), end=self.ts(d.get('end')),
                             note=str(d.get('note', ''))[:300], created=self.ts(d.get('created')) or timezone.now())
        self.count('boosts')

    # -------- documents

    def config(self, c):
        cfg = PlatformConfig.get()
        cfg.rate = int(c.get('rate') or cfg.rate)
        cfg.grace_days = int(c.get('grace') if c.get('grace') is not None else cfg.grace_days)
        cfg.escrow_days = int((c.get('stellar') or {}).get('escrowDays') or c.get('escrowDays') or cfg.escrow_days)
        an = c.get('announce') or {}
        cfg.announce_text, cfg.announce_active = str(an.get('text', ''))[:300], bool(an.get('active'))
        cfg.support_phone = str((c.get('support') or {}).get('phone') or cfg.support_phone)[:40]
        cfg.public_url = str(c.get('publicUrl', ''))[:200]
        cfg.save()
        for k, p in (c.get('plans') or {}).items():
            if k not in C.PLAN_ORDER:
                continue
            pl = Plan.objects.get(key=k)
            pl.name = p.get('name', pl.name)
            pl.price = _d(p.get('price'), pl.price)
            pl.commission = _d(p.get('commission'), pl.commission)
            for f, src in (('max_shops', 'maxShops'), ('max_products', 'maxProducts'), ('max_users', 'maxUsers'), ('boosts', 'boosts')):
                if p.get(src) is not None:
                    setattr(pl, f, int(p[src]))
            pl.save()

    def account(self, a):
        ly = a.get('loyalty') or {}
        acct = Account.objects.create(id=a['id'], name=a.get('name', 'Compte'), owner=a.get('owner', ''), phone=a.get('phone', ''),
                                      plan_id=a.get('plan') if a.get('plan') in C.PLAN_ORDER else 'essentiel',
                                      paid_until=self.ts(a.get('paidUntil')) or timezone.now(), created=self.ts(a.get('created')) or timezone.now(),
                                      ly_on=bool(ly.get('on')), ly_per=_d(ly.get('per'), Decimal('1')), ly_block=int(ly.get('block') or 100),
                                      ly_val=_d(ly.get('val'), Decimal('5')), ly_market=ly.get('market', True) is not False)
        self.count('comptes')
        if acct.phone:
            self.user(acct.phone, kind='shop', role='proprietaire', account=acct, display_name=acct.owner or acct.name, phone=acct.phone)

    def shop(self, s):
        acct = Account.objects.filter(pk=s.get('accountId')).first()
        if not acct:  # boutique sans compte : un compte est créé pour elle
            acct = Account.objects.create(id='a_' + s['id'], name=s.get('name', ''), phone=s.get('phone', ''),
                                          plan_id=s.get('plan') if s.get('plan') in C.PLAN_ORDER else 'essentiel',
                                          paid_until=self.ts(s.get('paidUntil')) or timezone.now(), created=self.ts(s.get('created')) or timezone.now())
        Shop.objects.create(id=s['id'], account=acct, name=s.get('name', ''), type=s.get('type') if s.get('type') in C.ETYPES else 'detail',
                            sector=s.get('sector', '')[:30], theme=s.get('theme', '')[:30], commune=s.get('commune') or 'Gombe',
                            phone=s.get('phone', ''), color=s.get('color', '#1f3fd6')[:9], desc=s.get('desc', ''),
                            status=s.get('status') if s.get('status') in dict(C.SHOP_STATUS) else 'attente', listed=s.get('listed') is not False,
                            pays=s.get('pays') or [], zones=s.get('zones') or [], tva=s.get('tva') == 'oui', kyc=s.get('kyc') or {},
                            reject_reason=s.get('rejectReason', '')[:160], created=self.ts(s.get('created')) or timezone.now())
        self.count('établissements')

    def member(self, t):
        shop = Shop.objects.filter(pk=t.get('shopId')).first()
        if not shop:
            return
        user = None
        if t.get('role') == 'proprietaire':
            user = User.objects.filter(username=login_key(t.get('phone', '')), member__isnull=True).first()
        TeamMember.objects.create(id=t['id'], shop=shop, name=t.get('name', ''), role=t.get('role') if t.get('role') in dict(C.SHOP_ROLES) else 'caissier',
                                  phone=t.get('phone', ''), user=user)
        self.count('équipe')

    def admin(self, a):
        if self.user(a.get('phone', ''), kind='admin', role=a.get('role') if a.get('role') in dict(C.ADMIN_ROLES) else 'support',
                     display_name=a.get('name', 'Équipe BNB'), phone=a.get('phone', '')):
            self.count('équipe BNB')

    def product(self, p):
        shop = Shop.objects.filter(pk=p.get('shopId')).first()
        if not shop:
            return
        g = p.get('gros') or {}
        pr = Product.objects.create(id=p['id'], shop=shop, name=p.get('name', ''), ref=p.get('ref', '')[:60], cat=p.get('cat', '')[:30],
                                    kind=p.get('kind', '')[:30], color=(p.get('color') or '#1f3fd6')[:9], wax=bool(p.get('wax')),
                                    price=_d(p.get('price'), Decimal('0')), unit=p.get('unit', '')[:20], weight=_d(p.get('weight')),
                                    min_stock=int(p.get('min') or 1), loc=str(p.get('loc', ''))[:60],
                                    gros_min=int(g['min']) if g.get('min') else None, gros_price=_d(g.get('price')), gros_pct=_d(g.get('pct')),
                                    desc=p.get('desc', ''), published=bool(p.get('published')), blocked=bool(p.get('blocked')),
                                    block_reason=str((p.get('block') or {}).get('reason', '') if isinstance(p.get('block'), dict) else '')[:160],
                                    created=self.ts(p.get('created')) or timezone.now())
        for i, v in enumerate(p.get('variants') or []):
            Variant.objects.create(product=pr, size=str(v.get('s', ''))[:40], color=str(v.get('c', ''))[:60], qty=int(v.get('q') or 0),
                                   price=_d(v.get('p')), cost=_d(v.get('k')), position=i)
        self.count('articles')

    def agent(self, a):
        pos = a.get('pos') or {}
        Agent.objects.create(id=a['id'], name=a.get('name', ''), phone=a.get('phone', ''), vehicle=a.get('vehicle') if a.get('vehicle') in C.VEH else 'moto',
                             commune=a.get('commune') or 'Gombe', owner='acct' if a.get('owner') == 'acct' else 'bnb',
                             account=Account.objects.filter(pk=a.get('accountId')).first(), shop=Shop.objects.filter(pk=a.get('shopId')).first(),
                             status='suspendu' if a.get('status') == 'suspendu' else 'actif', online=bool(a.get('online')),
                             code=make_password(str(a.get('code') or '0000')[:6]), lat=pos.get('lat'), lng=pos.get('lng'),
                             created=self.ts(a.get('created')) or timezone.now(), created_by=str(a.get('by', ''))[:160])
        self.count('livreurs')

    def order(self, o):
        shop = Shop.objects.filter(pk=o.get('shopId')).first()
        if not shop:
            return
        cu = o.get('customer') or {}
        lv = o.get('liv') or {}
        hist = [{'s': h.get('s'), 't': (self.ts(h.get('t')) or timezone.now()).isoformat()} for h in (o.get('hist') or [])]
        dl = next((h for h in (o.get('hist') or []) if h.get('s') == 'livree'), None)
        fr = lv.get('from') or {}
        od = Order.objects.create(
            id=o['id'], num=o.get('num') or o['id'], shop=shop, customer_name=cu.get('name', '')[:160], customer_phone=cu.get('phone', '')[:40],
            customer_commune=cu.get('commune') or 'Gombe', customer_addr=cu.get('addr', '')[:240], pay=o.get('pay') if o.get('pay') in dict(C.PAY_CHOICES) else 'livraison',
            operator=o.get('op', '')[:20], paid=bool(o.get('paid')), status=o.get('status') if o.get('status') in dict(C.ORDER_STATUS) else 'nouvelle',
            total=_d(o.get('total'), Decimal('0')), rate=_d(o.get('rate'), Decimal('10')), commission=_d(o.get('commission')),
            created=self.ts(o.get('created')) or timezone.now(), delivered_at=self.ts(dl.get('t')) if dl else None, hist=hist,
            liv=lv.get('st', '') if lv.get('st') in dict(C.LIV_STATES) else '', agent=Agent.objects.filter(pk=lv.get('agentId')).first(),
            offered_at=self.ts(lv.get('offeredAt')), accepted_at=self.ts(lv.get('acceptedAt')), taken_at=self.ts(lv.get('takenAt')),
            rcv_at=self.ts(lv.get('rcvAt')), validated_at=self.ts(lv.get('validatedAt')), from_lat=fr.get('lat'), from_lng=fr.get('lng'),
            tried=lv.get('tried') or [], liv_log=[{'t': (self.ts(x.get('t')) or timezone.now()).isoformat(), 'e': x.get('e', '')} for x in (lv.get('log') or [])],
            pay_state='paye' if o.get('paid') else '')
        if od.pay == 'livraison' and od.liv == 'validee':  # données importées : espèces déjà remises à la boutique
            Order.objects.filter(pk=od.pk).update(cash_remitted_at=od.validated_at or od.created)
        for it in o.get('items') or []:
            OrderItem.objects.create(order=od, product=Product.objects.filter(pk=it.get('pid')).first(), name=it.get('name', '')[:200],
                                     size=str(it.get('s', ''))[:40], color=str(it.get('c', ''))[:60], qty=int(it.get('q') or 1), unit_price=_d(it.get('u'), Decimal('0')))
        self.count('commandes')

    def sale(self, v):
        shop = Shop.objects.filter(pk=v.get('shopId')).first()
        if not shop:
            return
        ly = v.get('ly') or {}
        sa = Sale.objects.create(id=v['id'], shop=shop, created=self.ts(v.get('created')) or timezone.now(), pay=v.get('pay') if v.get('pay') in dict(C.POS_PAY) else 'especes',
                                 total=_d(v.get('total'), Decimal('0')), gross=_d(v.get('gross'), _d(v.get('total'), Decimal('0'))), discount=_d(ly.get('disc'), Decimal('0')),
                                 client=str(v.get('client', ''))[:160], phone=str(v.get('phone', ''))[:40], ly_gain=int(ly.get('gain') or 0), ly_used=int(ly.get('used') or 0))
        for it in v.get('items') or []:
            SaleItem.objects.create(sale=sa, product=Product.objects.filter(pk=it.get('pid')).first(), name=it.get('name', '')[:200],
                                    size=str(it.get('s', ''))[:40], color=str(it.get('c', ''))[:60], qty=int(it.get('q') or 1), unit_price=_d(it.get('u'), Decimal('0')))
        self.count('ventes en caisse')

    def wallet(self, w):
        shop = Shop.objects.filter(pk=w.get('shopId')).first()
        if not shop:
            return
        st = w.get('status') or 'execute'
        WalletEntry.objects.create(id=w['id'], shop=shop, created=self.ts(w.get('created')) or timezone.now(), type=w.get('type', '')[:20],
                                   label=str(w.get('label', ''))[:200], amount=_d(w.get('amount'), Decimal('0')), ref=str(w.get('ref', ''))[:80],
                                   status=st, counted=not (w.get('type') == 'retrait' and st != 'execute'))
        self.count('portefeuille')

    def transfer(self, t):
        a, f, d = Account.objects.filter(pk=t.get('accountId')).first(), Shop.objects.filter(pk=t.get('shopId')).first(), Shop.objects.filter(pk=t.get('toShopId')).first()
        if not (a and f and d):
            return
        tr = Transfer.objects.create(id=t['id'], account=a, from_shop=f, to_shop=d, num=t.get('num', '')[:20], status=t.get('status') if t.get('status') in ('envoye', 'recu', 'annule') else 'envoye',
                                     note=str(t.get('note', ''))[:300], created=self.ts(t.get('created')) or timezone.now(), sent_by=str(t.get('sentBy', ''))[:160],
                                     received_at=self.ts(t.get('receivedAt')), received_by=str(t.get('receivedBy', ''))[:160], closed_at=self.ts(t.get('closedAt')))
        for line in t.get('lines') or []:
            v = line.get('v') or {}
            TransferLine.objects.create(transfer=tr, product=Product.objects.filter(pk=line.get('pid')).first(), to_product=Product.objects.filter(pk=line.get('toPid')).first(),
                                        name=line.get('name', '')[:200], ref=line.get('ref', '')[:60], kind=line.get('kind', '')[:30], size=str(line.get('s', ''))[:40],
                                        color=str(line.get('c', ''))[:60], price=_d(v.get('p')), cost=_d(v.get('k')), qty=int(line.get('q') or 0),
                                        qty_received=int(line['qr']) if line.get('qr') is not None else None)
        self.count('transferts')

    def loyalty(self, m):
        key = m.get('acct', '')
        a = Account.objects.filter(pk=key[2:] if key.startswith('s_') else key).first()
        if key.startswith('s_'):
            s = Shop.objects.filter(pk=key[2:]).first()
            a = s.account if s else None
        if not a:
            return
        lm = LoyaltyMember.objects.create(account=a, phone9=phone9(m.get('phone', '')), phone=m.get('phone', '')[:40], name=str(m.get('name', ''))[:60],
                                          points=int(m.get('points') or 0), earned=int(m.get('earned') or 0), spent=int(m.get('spent') or 0),
                                          visits=int(m.get('visits') or 0), created=self.ts(m.get('created')) or timezone.now(), last_at=self.ts(m.get('t')) or timezone.now())
        for h in reversed(m.get('hist') or []):
            LoyaltyEvent.objects.create(member=lm, t=self.ts(h.get('t')) or timezone.now(), gain=int(h.get('g') or 0), used=int(h.get('u') or 0),
                                        adj=int(h.get('a') or 0), ref=str(h.get('ref', ''))[:80], note=str(h.get('note', ''))[:120], shop=Shop.objects.filter(pk=h.get('sid')).first())
        self.count('fidélité')
