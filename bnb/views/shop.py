"""Espace boutique : modules du commerçant (propriétaire, gérant, caissier)."""
from datetime import timedelta
from decimal import Decimal

from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import access
from .. import constants as C
from .. import promos
from .. import geo
from .. import images
from .. import services as S
from ..access import can_write, shop_view
from ..models import (Agent, LoyaltyMember, Order, Photo, Plan, Product, Repair, Sale, Shop, TeamMember, Transfer, Variant, Warranty)
from ..utils import dec, digits, fmt_money, phone9, plural, to_int


def back(request, module, **q):
    url = reverse('bnb:shop_module', args=[module])
    if q:
        url += '?' + '&'.join(f'{k}={v}' for k, v in q.items())
    return redirect(url)


def banners(shop):
    cfg = S.cfg()
    out = []
    if cfg.announce_active and cfg.announce_text:
        out.append({'c': 'blue', 'html': f'<b>Message de BNB :</b> {cfg.announce_text}'})
    st = shop.state()
    if st['k'] == 'refusee':
        out.append({'c': 'bad', 'html': f'<b>Inscription refusée par BNB ({C.STEP_NAME.get(shop.reject_step, "").lower()}) : {shop.reject_reason}.</b> Corrigez le point indiqué puis contactez le support pour un nouvel examen.'})
    elif st['k'] == 'attente':
        cur = shop.current_step() or 'mod'
        n = C.STEPS.index(cur)
        steps = ' → '.join(('✓ ' if i < n else '') + C.STEP_NAME[s] for i, s in enumerate(C.STEPS))
        out.append({'c': 'warn', 'html': f'<b>Validation BNB en cours : étape {n + 1} sur 3 ({C.STEP_NAME[cur]}).</b> {steps}. Ajoutez déjà vos articles : ils apparaîtront sur le Market dès l’activation.'})
        from .. import documents as D
        miss = D.missing(shop)
        if miss:
            out.append({'c': 'bad', 'html': f'<b>Documents à joindre pour la validation :</b> {", ".join(miss)}. Ils sont chiffrés dès l’envoi ; seule l’équipe de validation BNB peut les ouvrir.',
                        'link': reverse('bnb:shop_module', args=['documents']), 'label': 'Joindre les documents'})
    elif st['k'] == 'suspendue':
        out.append({'c': 'bad', 'html': '<b>Boutique suspendue par BNB.</b> Vos articles sont retirés du Market. Contactez le support BNB.'})
    elif st['k'] == 'grace':
        out.append({'c': 'warn', 'html': f'<b>Abonnement expiré : {st["l"].lower()}.</b> Renouvelez le forfait pour rester visible.', 'link': reverse('bnb:shop_module', args=['forfait']), 'label': 'Renouveler'})
    elif st['k'] == 'lecture':
        out.append({'c': 'bad', 'html': '<b>Abonnement impayé : consultation seule.</b> Vos articles sont retirés du Market jusqu’au paiement.', 'link': reverse('bnb:shop_module', args=['forfait']), 'label': 'Payer le forfait'})
    inc = Transfer.objects.filter(to_shop=shop, status='envoye').select_related('from_shop')
    if inc:
        names = ', '.join(sorted({t.from_shop.name for t in inc}))
        out.append({'c': 'blue', 'html': f'<b>{"Un transfert de stock arrive" if len(inc) == 1 else str(len(inc)) + " transferts de stock arrivent"}</b> depuis {names} : vérifiez les quantités et réceptionnez-les.',
                    'link': reverse('bnb:shop_module', args=['transferts']), 'label': 'Réceptionner'})
    return out


def ctx(request, shop, **kw):
    acct = shop.account
    m = request.module or {}
    d = {
        'space': 'Espace boutique', 'shop': shop, 'shops': list(request.user.shops_allowed()), 'state': shop.state(),
        'balance': shop.balance(), 'banners': banners(shop), 'acct': acct,
        'can_wallet': request.user.role in C.MGR,
        'badges': {'commandes': shop.orders.filter(status='nouvelle').count() + shop.disputes.filter(status='ouvert').count(),
                   'transferts': Transfer.objects.filter(to_shop=shop, status='envoye').count(),
                   'messages': shop.messages.filter(sender='client', read=False).count(),
                   'avis': shop.reviews.filter(reply='', hidden=False).count(),
                   'devis': shop.quotes.filter(status='accepte').count()},
        'plan_needed': Plan.objects.filter(key=m.get('plan')).first() if m.get('plan') else None,
    }
    d.update(kw)
    return d


@require_POST
def switch(request):
    if not request.user.is_authenticated or request.user.kind != 'shop':
        return redirect('bnb:login')
    s = request.user.shops_allowed().filter(pk=request.POST.get('shop')).first()
    if s:
        request.session['shop_id'] = s.id
    return redirect('bnb:shop_module', module='tableau')


def home(request):
    return redirect('bnb:shop_module', module='tableau')


def module(request, module):
    fn = MODULES.get(module)
    if not fn:
        return redirect('bnb:shop_module', module='tableau')
    return fn(request)


# ---------------------------------------------------------------- tableau de bord

@shop_view('tableau')
def tableau(request, shop):
    now = timezone.now()
    d0 = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
    m30 = now - timedelta(days=30)
    sales = shop.sales.all()
    orders = shop.orders.all()
    today = sales.filter(created__gte=d0).aggregate(s=Sum('total'))['s'] or 0
    ca = (sales.filter(created__gte=m30).aggregate(s=Sum('total'))['s'] or 0) + (orders.filter(status='livree', delivered_at__gte=m30).aggregate(s=Sum('total'))['s'] or 0)
    todo = orders.filter(status__in=('nouvelle', 'confirmee')).count()
    low = [(v.product, v) for v in Variant.objects.filter(product__shop=shop).select_related('product') if v.qty <= (v.product.min_stock or 1)][:8]
    recent = sorted([{'t': s.created, 'l': 'Vente en caisse', 'm': s.total} for s in sales[:6]] +
                    [{'t': o.created, 'l': f'Commande {o.num} · {dict(C.ORDER_STATUS)[o.status]}', 'm': o.total} for o in orders[:6]], key=lambda x: x['t'], reverse=True)[:6]
    days = []
    for i in range(13, -1, -1):
        a = d0 - timedelta(days=i)
        b = a + timedelta(days=1)
        v = (sales.filter(created__gte=a, created__lt=b).aggregate(s=Sum('total'))['s'] or 0) + (orders.filter(status='livree', delivered_at__gte=a, delivered_at__lt=b).aggregate(s=Sum('total'))['s'] or 0)
        days.append({'d': a, 'v': v})
    mx = max([x['v'] for x in days] + [1])
    for x in days:
        x['h'] = int(x['v'] / mx * 100)
    pl = shop.account.plan
    return render(request, 'bnb/shop/tableau.html', ctx(request, shop, today=today, ca=ca, todo=todo, low=low, recent=recent, days=days,
                                                      n_products=shop.products.count(), n_users=shop.team.count(), plan=pl,
                                                      escrow=orders.filter(paid=True).exclude(status__in=('livree', 'annulee')).aggregate(s=Sum('total'))['s'] or 0))


# ---------------------------------------------------------------- commandes

@shop_view('commandes')
def commandes(request, shop):
    S.expire_offers()
    if request.method == 'POST' and can_write(request, shop):
        o = get_object_or_404(Order, pk=request.POST.get('id'), shop=shop)
        act = request.POST.get('act')
        try:
            if act == 'step':
                S.order_step(o, request.POST.get('k'), request.user)
                messages.success(request, f'{o.num} : {dict(C.ORDER_STATUS)[request.POST.get("k")].lower()}.')
            elif act == 'dispute_reply':
                from .. import commerce as K
                dsp = get_object_or_404(o.disputes, pk=request.POST.get('d'))
                K.dispute_shop_reply(dsp, request.POST.get('text', ''))
                messages.success(request, f'{o.num} : réponse transmise au support BNB.')
            elif act == 'serials':
                S.order_serials(o, request.POST)
                messages.success(request, f'{o.num} : numéros de série enregistrés.')
            elif act == 'retry':
                o.tried = []
                S.dispatch(o)
                messages.success(request, 'Recherche d’un livreur relancée.' if o.liv == 'proposee' else 'Aucun livreur disponible pour le moment.')
        except S.BnbError as e:
            messages.error(request, str(e))
        return back(request, 'commandes', st=request.GET.get('st', ''))
    st = request.GET.get('st', '')
    q = request.GET.get('q', '').strip()
    qs = shop.orders.select_related('agent').prefetch_related('items')
    if st:
        qs = qs.filter(status=st)
    if q:
        qs = qs.filter(Q(num__icontains=q) | Q(customer_name__icontains=q) | Q(customer_phone__icontains=q))
    counts = dict(shop.orders.order_by().values_list('status').annotate(n=Count('id')))
    return render(request, 'bnb/shop/commandes.html', ctx(request, shop, orders=qs[:100], st=st, q=q, counts=counts, statuses=C.ORDER_STATUS))


# ---------------------------------------------------------------- caisse

@shop_view('caisse')
def caisse(request, shop):
    key = f'ticket:{shop.id}'
    ticket = request.session.get(key) or {}
    acct = shop.account
    if request.method == 'POST' and can_write(request, shop):
        act = request.POST.get('act')
        vid = str(to_int(request.POST.get('v')))
        if act == 'add':
            v = Variant.objects.filter(pk=vid, product__shop=shop).first()
            if v and int(ticket.get(vid, 0)) < v.qty:
                ticket[vid] = int(ticket.get(vid, 0)) + 1
        elif act == 'q':
            n = int(ticket.get(vid, 0)) + to_int(request.POST.get('d'))
            v = Variant.objects.filter(pk=vid, product__shop=shop).first()
            if n <= 0 or not v:
                ticket.pop(vid, None)
            else:
                ticket[vid] = min(n, v.qty)
        elif act == 'clear':
            ticket = {}
        elif act == 'pay':
            P = request.POST
            lines_ = [(int(k), q) for k, q in ticket.items()]
            sn = {int(k): P.get(f'sn_{k}', '') for k in ticket}
            try:
                if P.get('pay') == 'credit':
                    from .. import credit
                    sale, _debt = credit.sell(shop, lines_, P.get('client', ''), P.get('cphone') or P.get('phone', ''), P.get('deposit', 0),
                                              P.get('deposit_pay', 'especes'), request.user, serials=sn, promo_code=P.get('promo', ''))
                else:
                    sale = S.pos_sale(shop, lines_, P.get('pay', 'especes'), P.get('client', ''), P.get('phone', '') or P.get('cphone', ''),
                                      P.get('use') == '1', request.user, serials=sn, promo_code=P.get('promo', ''), avoir_code=P.get('avoir', ''))
            except S.BnbError as e:
                messages.error(request, str(e))
                request.session[f'sn:{shop.id}'] = {k: request.POST.get(f'sn_{k}', '')[:400] for k in ticket}
            else:
                ticket = {}
                request.session[key] = ticket
                request.session.pop(f'sn:{shop.id}', None)
                return redirect('bnb:shop_receipt', sid=sale.id)
        request.session[key] = ticket
        return back(request, 'caisse', q=request.GET.get('q', ''))
    q = request.GET.get('q', '').strip()
    prods = shop.products.prefetch_related('variants', 'photos')
    if q:
        prods = prods.filter(Q(name__icontains=q) | Q(ref__icontains=q))
    vs = {v.id: v for v in Variant.objects.filter(id__in=[int(k) for k in ticket], product__shop=shop).select_related('product')}
    lines = []
    for k, n in ticket.items():
        v = vs.get(int(k))
        if v:
            u, lp, plabel, _p = promos.line_price(v.product, v, n, 'caisse')
            lines.append({'v': v, 'q': n, 'u': u, 't': u * n, 'lp': lp, 'promo': plabel, 'sn': (request.session.get(f'sn:{shop.id}') or {}).get(k, '')})
    total = sum((x['t'] for x in lines), Decimal('0'))
    phone = request.GET.get('tel', '')
    mem = S.ly_member(acct, phone) if acct.loyalty_on() and len(phone9(phone)) >= 9 else None
    red = S.ly_redeem(acct, mem.points, total) if mem else (0, Decimal('0'))
    from .. import cash
    return render(request, 'bnb/shop/caisse.html', ctx(request, shop, prods=prods[:60], q=q, lines=lines, total=total, pospay=C.POS_PAY,
                                                     ly=acct.loyalty_on(), phone=phone, mem=mem, red=red, credit_on=shop.credit_active(),
                                                     session=cash.current(shop), avoir=request.GET.get('avoir', ''),
                                                     inticket={int(k): n for k, n in ticket.items()},
                                                     wt=any(x['v'].product.warranty_months for x in lines)))


def receipt(request, sid):
    if not request.user.is_authenticated or request.user.kind != 'shop':
        return redirect('bnb:login')
    sale = get_object_or_404(Sale.objects.select_related('shop'), pk=sid, shop__in=request.user.shops_allowed())
    m = S.ly_member(sale.shop.account, sale.phone) if sale.phone else None
    return render(request, 'bnb/shop/receipt.html', {'sale': sale, 'member': m})


# ---------------------------------------------------------------- articles

@shop_view('articles')
def articles(request, shop):
    q = request.GET.get('q', '').strip()
    prods = shop.products.prefetch_related('variants', 'photos')
    if q:
        prods = prods.filter(Q(name__icontains=q) | Q(ref__icontains=q))
    return render(request, 'bnb/shop/articles.html', ctx(request, shop, prods=prods, q=q))


def _product_form(request, shop, p):
    P = request.POST
    if not P.get('name', '').strip():
        raise S.BnbError('Indiquez le nom de l’article.')
    p.name = P['name'].strip()[:200]
    p.ref = P.get('ref', '').strip()[:60]
    p.cat = P.get('cat', '')[:30]
    p.kind = P.get('kind', '')[:30]
    p.color = P.get('color', '#1f3fd6')[:9]
    p.wax = P.get('wax') == '1'
    p.price = dec(P.get('price'))
    p.unit = P.get('unit', '')[:20]
    p.min_stock = to_int(P.get('min_stock'), 1)
    p.loc = P.get('loc', '').strip()[:60]
    p.desc = P.get('desc', '').strip()[:2000]
    p.gros_min = to_int(P.get('gros_min')) or None
    p.gros_price = dec(P.get('gros_price'), None)
    p.gros_pct = dec(P.get('gros_pct'), None)
    p.published = P.get('published') == '1'
    if P.get('el') == '1':
        p.brand = P.get('brand', '').strip()[:60]
        p.model = P.get('model', '').strip()[:80]
        p.condition = P.get('condition') if P.get('condition') in dict(C.CONDITIONS) else 'neuf'
        p.warranty_months = max(0, min(120, to_int(P.get('warranty_months'), 0)))
        p.serial_tracked = P.get('serial_tracked') == '1'
        p.bulky = P.get('bulky') == '1'
        specs = []
        for line in P.get('specs', '').splitlines()[:30]:
            a, _, b = line.partition(':')
            if a.strip():
                specs.append([a.strip()[:60], b.strip()[:120]])
        p.specs = specs
    if p.price <= 0:
        raise S.BnbError('Indiquez un prix.')
    sizes, colors, qtys, prices = P.getlist('v_size'), P.getlist('v_color'), P.getlist('v_qty'), P.getlist('v_price')
    rows = []
    for i, sz in enumerate(sizes):
        sz = sz.strip()
        if not sz and not (colors[i] if i < len(colors) else '').strip():
            continue
        rows.append((sz[:40] or 'Unique', (colors[i] if i < len(colors) else '').strip()[:60], max(0, to_int(qtys[i] if i < len(qtys) else 0)), dec(prices[i] if i < len(prices) else '', None)))
    if not rows:
        raise S.BnbError('Ajoutez au moins une taille ou un format, avec sa quantité.')
    return rows


@shop_view('articles')
def article_edit(request, shop, pid=None):
    p = get_object_or_404(Product, pk=pid, shop=shop) if pid else Product(shop=shop, color=C.PALETTE[0])
    if request.method == 'POST' and can_write(request, shop):
        act = request.POST.get('act', 'save')
        if act == 'delete' and p.pk:
            if p.orderitem_set.exists():
                p.published = False
                p.save(update_fields=['published'])
                messages.success(request, 'Article déjà commandé : il est retiré du Market au lieu d’être supprimé.')
            else:
                p.delete()
                messages.success(request, 'Article supprimé.')
            return back(request, 'articles')
        if act in ('delphoto', 'mainphoto') and p.pk:
            ph = Photo.objects.filter(pk=request.POST.get('photo'), product=p).first()
            if ph:
                rest = [x for x in p.photos.all() if x.pk != ph.pk]
                if act == 'delphoto':
                    ph.image.delete(save=False)
                    if ph.thumb:
                        ph.thumb.delete(save=False)
                    ph.delete()
                    messages.success(request, 'Photo retirée.')
                else:
                    rest.insert(0, ph)
                    messages.success(request, 'Photo principale changée : c’est elle qui s’affiche sur le Market.')
                for i, x in enumerate(rest):  # positions 0, 1, 2… sans trou
                    if x.position != i:
                        Photo.objects.filter(pk=x.pk).update(position=i)
            return redirect('bnb:shop_article', pid=p.pk)
        pl = shop.account.plan
        if not p.pk and pl.max_products and shop.products.count() >= pl.max_products:
            messages.error(request, f'Forfait {pl.name} : {pl.max_products} articles au maximum par établissement.')
            return back(request, 'articles')
        try:
            rows = _product_form(request, shop, p)
            files = request.FILES.getlist('photos')  # facultatives : sans photo, l'article garde son dessin
            skipped = 0
            with transaction.atomic():
                p.save()
                keep = []
                old = list(p.variants.all())
                for i, (sz, col, qty, price) in enumerate(rows):
                    v = next((x for x in old if x.size == sz and x.color == col and x.id not in keep), None) or Variant(product=p)
                    v.size, v.color, v.qty, v.price, v.position = sz, col, qty, price, i
                    v.save()
                    keep.append(v.id)
                p.variants.exclude(id__in=keep).delete()
                n = p.photos.count()
                room = max(0, C.MAX_PHOTOS - n)
                skipped = max(0, len(files) - room)
                for f in files[:room]:
                    try:
                        main, small = images.process(f)  # vraie image vérifiée, réduite, sans métadonnées
                    except images.BadImage as e:
                        raise S.BnbError(str(e))
                    Photo.objects.create(product=p, image=main, thumb=small, position=n)
                    n += 1
        except S.BnbError as e:
            messages.error(request, str(e))
            return redirect('bnb:shop_article', pid=p.pk) if p.pk else back(request, 'articles')
        messages.success(request, 'Article enregistré.' + (' Il est publié sur le Market.' if p.published and shop.visible() else ''))
        if skipped:
            messages.error(request, f'{C.MAX_PHOTOS} photos au plus par article : {skipped} photo{"s" if skipped > 1 else ""} '
                                    f'non ajoutée{"s" if skipped > 1 else ""}. Retirez-en une pour en mettre une autre.')
        return back(request, 'articles')
    segs = shop.segments
    cats = [c for sg in segs for c in C.SEG_CATS[sg]]
    kinds = [k for sg in segs for k in C.SEG_KINDS[sg]]
    el = 'electro' in segs
    if not p.pk and el and request.method == 'GET':
        # appareils : garantie d'un an et suivi par numéro de série par défaut
        p.cat, p.kind, p.color, p.warranty_months, p.serial_tracked = 'electromenager', 'frigo', '#e5e7eb', 12, True
    variants = list(p.variants.all()) if p.pk else []
    photos = list(p.photos.all()) if p.pk else []
    return render(request, 'bnb/shop/article_edit.html', ctx(request, shop, p=p, variants=variants + [None] * max(1, 4 - len(variants)),
                                                           photos=photos, max_photos=C.MAX_PHOTOS, photo_room=max(0, C.MAX_PHOTOS - len(photos)), cats=cats, kinds=kinds, units=C.UNITS,
                                                           gros_ok=shop.type in C.GROS_TYPES or shop.is_depot, el=el, mode='mode' in segs,
                                                           conditions=C.CONDITIONS, serial_kinds=C.SERIAL_KINDS, bulky_kinds=C.BULKY_KINDS))


# ---------------------------------------------------------------- transferts

@shop_view('transferts')
def transferts(request, shop):
    acct = shop.account
    others = list(acct.shops.exclude(pk=shop.pk).exclude(status='refusee'))
    key = f'transfer:{shop.id}'
    bon = request.session.get(key) or {}
    if request.method == 'POST' and can_write(request, shop):
        act = request.POST.get('act')
        try:
            if act == 'add':
                vid = str(to_int(request.POST.get('v')))
                v = Variant.objects.filter(pk=vid, product__shop=shop).first()
                if v and int(bon.get(vid, 0)) < v.qty:
                    bon[vid] = int(bon.get(vid, 0)) + 1
            elif act == 'q':
                vid = str(to_int(request.POST.get('v')))
                n = int(bon.get(vid, 0)) + to_int(request.POST.get('d'))
                v = Variant.objects.filter(pk=vid, product__shop=shop).first()
                if n <= 0 or not v:
                    bon.pop(vid, None)
                else:
                    bon[vid] = min(n, v.qty)
            elif act == 'send':
                dst = acct.shops.filter(pk=request.POST.get('to')).first()
                t = S.transfer_send(shop, dst, [(int(k), q) for k, q in bon.items()], request.POST.get('note', ''), request.user)
                bon = {}
                messages.success(request, f'{t.num} envoyé à {t.to_shop.name} : {plural(t.units(), "unité")} en route. {t.to_shop.name} le réceptionnera.')
            elif act == 'cancel':
                t = get_object_or_404(Transfer, pk=request.POST.get('id'), from_shop=shop)
                S.transfer_cancel(t, request.user)
                messages.success(request, f'{t.num} annulé : le stock est revenu dans {shop.name}.')
            elif act == 'receive':
                t = get_object_or_404(Transfer, pk=request.POST.get('id'), to_shop=shop)
                got = {line.id: to_int(request.POST.get(f'qr_{line.id}'), line.qty) for line in t.lines.all()}
                t, made = S.transfer_receive(t, got, request.user)
                gap = t.gap()
                messages.success(request, f'{t.num} réceptionné : {plural(sum(x.qty_received or 0 for x in t.lines.all()), "unité")} en stock'
                                 + (f', écart de {plural(gap, "unité")} noté' if gap else '') + (f', {plural(made, "article")} créé{"s" if made > 1 else ""}' if made else '') + '.')
        except S.BnbError as e:
            messages.error(request, str(e))
        request.session[key] = bon
        return back(request, 'transferts', to=request.POST.get('to', ''))
    to = acct.shops.filter(pk=request.GET.get('to')).first() or next((x for x in others if x.is_depot and not shop.is_depot), None) or (others[0] if others else None)
    vs = {v.id: v for v in Variant.objects.filter(id__in=[int(k) for k in bon], product__shop=shop).select_related('product')}
    lines = [{'v': vs[int(k)], 'q': n} for k, n in bon.items() if int(k) in vs]
    q = request.GET.get('q', '').strip()
    prods = shop.products.prefetch_related('variants', 'photos').filter(variants__qty__gt=0).distinct()
    if q:
        prods = prods.filter(Q(name__icontains=q) | Q(ref__icontains=q))
    T = Transfer.objects.filter(Q(from_shop=shop) | Q(to_shop=shop)).select_related('from_shop', 'to_shop').prefetch_related('lines')
    m30 = timezone.now() - timedelta(days=30)
    rec30 = [t for t in T if t.status == 'recu' and t.received_at and t.received_at >= m30]
    missing = []
    if to:
        for x in lines:
            p = x['v'].product
            if not Product.objects.filter(shop=to).filter(Q(ref=p.ref) if p.ref else Q(pk__in=[])).exists() and not Product.objects.filter(shop=to, name__iexact=p.name, kind=p.kind).exists():
                missing.append(p.name)
    return render(request, 'bnb/shop/transferts.html', ctx(request, shop, others=others, to=to, lines=lines, units=sum(x['q'] for x in lines), prods=prods[:40], q=q,
                                                         incoming=[t for t in T if t.to_shop_id == shop.id and t.status == 'envoye'],
                                                         outgoing=[t for t in T if t.from_shop_id == shop.id and t.status == 'envoye'],
                                                         history=T[:60], rec30=len(rec30), rec30_units=sum(t.units() for t in rec30), gap30=sum(t.gap() for t in rec30),
                                                         missing=sorted(set(missing)), has_depot=acct.shops.filter(type='depot').exists(),
                                                         inbon={int(k): n for k, n in bon.items()}))


# ---------------------------------------------------------------- fidélité

@shop_view('fidelite')
def fidelite(request, shop):
    acct = shop.account
    if request.method == 'POST' and can_write(request, shop):
        act = request.POST.get('act')
        P = request.POST
        try:
            if act == 'rules':
                per, block, val = dec(P.get('per')), to_int(P.get('block')), dec(P.get('val'))
                if per <= 0 or block < 1 or val <= 0:
                    raise S.BnbError('Vérifiez les points par dollar, le nombre de points et le montant de la réduction.')
                acct.ly_on, acct.ly_per, acct.ly_block, acct.ly_val, acct.ly_market = P.get('on') == '1', per, block, val, P.get('market') == '1'
                acct.save()
                messages.success(request, 'Règles enregistrées : le programme de fidélité est actif.' if acct.ly_on else 'Règles enregistrées : le programme est arrêté, les points sont conservés.')
            elif act == 'add':
                if not P.get('name', '').strip() or len(digits(P.get('phone'))) < 9:
                    raise S.BnbError('Indiquez le nom et un téléphone valide.')
                if S.ly_member(acct, P['phone']):
                    raise S.BnbError('Ce numéro est déjà membre.')
                S.ly_apply(acct, P['phone'], P['name'], note='Inscription', shop=shop)
                messages.success(request, f'{P["name"].strip()} est inscrit au programme de fidélité.')
            elif act == 'adj':
                m = get_object_or_404(LoyaltyMember, pk=P.get('id'), account=acct)
                n = to_int(P.get('n'))
                if not n or not P.get('why', '').strip():
                    raise S.BnbError('Indiquez un nombre de points et le motif de l’ajustement.')
                S.ly_apply(acct, m.phone, adj=n, note='Ajustement : ' + P['why'].strip(), shop=shop)
                messages.success(request, f'Solde de {m.name or m.phone} ajusté de {n:+d} points.')
        except S.BnbError as e:
            messages.error(request, str(e))
        return back(request, 'fidelite')
    q = request.GET.get('q', '').strip()
    M = acct.loyalty.all()
    if q:
        M = M.filter(Q(name__icontains=q) | Q(phone__icontains=q))
    m30 = timezone.now() - timedelta(days=30)
    pts = acct.loyalty.aggregate(s=Sum('points'))['s'] or 0
    disc30 = Sale.objects.filter(shop__account=acct, created__gte=m30).aggregate(s=Sum('discount'))['s'] or 0
    opened = acct.loyalty.filter(pk=to_int(request.GET.get('m'))).first()
    rate = (acct.ly_val * acct.ly_per / acct.ly_block * 100) if acct.ly_block else 0
    return render(request, 'bnb/shop/fidelite.html', ctx(request, shop, members=M[:80], q=q, n_members=acct.loyalty.count(),
                                                       active30=acct.loyalty.filter(last_at__gte=m30).count(), pts=pts,
                                                       pts_value=(Decimal(pts) * acct.ly_val / acct.ly_block) if acct.ly_block else 0,
                                                       disc30=disc30, opened=opened, events=opened.events.select_related('shop')[:40] if opened else [],
                                                       rate=rate, example=int(50 * acct.ly_per)))


# ---------------------------------------------------------------- établissements

@shop_view('etabs')
def etabs(request, shop):
    acct = shop.account
    if request.method == 'POST':
        try:
            s = S.add_establishment(acct, request.POST, request.user)
            request.session['shop_id'] = s.id
            messages.success(request, 'Dépôt ajouté au compte. Après validation par BNB, il pourra envoyer et recevoir des transferts.' if s.is_depot
                             else 'Établissement ajouté au compte. Il apparaîtra sur le Market après validation par BNB.')
            return redirect('bnb:shop_module', module='tableau')
        except S.BnbError as e:
            messages.error(request, str(e))
            return back(request, 'etabs')
    m30 = timezone.now() - timedelta(days=30)
    rows = []
    for x in acct.shops.all():
        ca = (x.sales.filter(created__gte=m30).aggregate(s=Sum('total'))['s'] or 0) + (x.orders.filter(status='livree', delivered_at__gte=m30).aggregate(s=Sum('total'))['s'] or 0)
        rows.append({'x': x, 'st': x.state(), 'ca': ca, 'todo': x.orders.filter(status__in=('nouvelle', 'confirmee')).count(), 'n': x.products.count(), 'b': x.balance()})
    pl = acct.plan
    used = acct.shops.exclude(status='refusee').count()
    return render(request, 'bnb/shop/etabs.html', ctx(request, shop, rows=rows, used=used, mx=pl.max_shops, full=bool(pl.max_shops and used >= pl.max_shops),
                                                    total_ca=sum(r['ca'] for r in rows), total_b=sum(r['b'] for r in rows),
                                                    etypes=C.ETYPES, communes=C.COMMUNES, preset=request.GET.get('t', 'detail')))


# ---------------------------------------------------------------- portefeuille (paiements pawaPay)

@shop_view('portefeuille')
def portefeuille(request, shop):
    from .. import pawapay, payments
    P = request.POST
    if request.method == 'POST' and can_write(request, shop):
        act = P.get('act')
        try:
            if act == 'number':
                if request.user.role != 'proprietaire':
                    raise S.BnbError('Seul le propriétaire change le numéro de retrait.')
                S.set_payout_number(shop, P.get('phone', ''), P.get('op', ''), request.user)
                messages.success(request, f'Numéro de retrait enregistré : premier retrait possible dans {S.cfg().payout_hold_hours} heures.')
            elif act == 'code':
                S.withdraw_code(shop, request.user, dec(P.get('amount')))
                request.session['wd_amount'] = str(dec(P.get('amount')))
                messages.success(request, 'Code de retrait envoyé par SMS : saisissez-le pour confirmer.')
            elif act == 'withdraw':
                e = S.withdraw(shop, dec(P.get('amount')), P.get('code', ''), request.user)
                request.session.pop('wd_amount', None)
                messages.success(request, f'Retrait de {fmt_money(-e.amount)} envoyé à pawaPay : il arrive en général en quelques minutes.')
            elif act == 'recharge':
                p = S.recharge(shop, dec(P.get('amount')), P.get('op', ''), P.get('phone', ''), request.user)
                request.session['payments'] = ((request.session.get('payments') or []) + [p.id])[-10:]
                messages.success(request, f'Demande de paiement de {fmt_money(p.amount)} envoyée : validez-la sur le téléphone avec votre code PIN.')
        except S.BnbError as e:
            messages.error(request, str(e))
        return back(request, 'portefeuille')
    pays = list(shop.payments.order_by('-created')[:20])
    for p in pays:
        if p.is_open:
            payments.refresh(p)
    entries = list(shop.wallet.all()[:200])
    bad = sum(1 for e in entries if e.integrity() == 'bad')
    escrow = shop.orders.filter(paid=True).exclude(status__in=('livree', 'annulee'))
    by = {}
    for e in shop.wallet.filter(counted=True).order_by().values('type').annotate(s=Sum('amount')):
        by[e['type']] = abs(e['s'] or 0)
    ready = S.payout_ready_at(shop)
    return render(request, 'bnb/shop/portefeuille.html', ctx(
        request, shop, entries=entries, bad=bad, escrow=escrow, escrow_total=escrow.aggregate(s=Sum('total'))['s'] or 0, by=by,
        ops=list(pawapay.PROVIDERS), esc_days=S.cfg().escrow_days, now=timezone.now(), pays=pays, live=pawapay.configured(),
        payout_masked=payments.masked(shop.payout_phone), ready=ready, waiting=bool(ready and ready > timezone.now()),
        cap=S.cfg().payout_daily_cap, today=S.withdrawn_today(shop), wd_amount=request.session.get('wd_amount', ''),
        is_owner=request.user.role == 'proprietaire'))


# ---------------------------------------------------------------- livreurs du compte

@shop_view('livreurs')
def livreurs(request, shop):
    acct = shop.account
    if request.method == 'POST' and can_write(request, shop):
        P = request.POST
        act = P.get('act')
        if act == 'add':
            try:
                a, code = S.create_agent(P.get('name', ''), P.get('phone', ''), P.get('vehicle', 'moto'), P.get('commune', shop.commune),
                                         owner='acct', account=acct, shop=shop, by=request.user.label)
                messages.success(request, f'{a.name} est ajouté. Son code LivBNB lui est envoyé par SMS (à lui remettre en main propre si besoin : {code}).')
            except S.BnbError as e:
                messages.error(request, str(e))
        elif act == 'cash':
            from .. import delivery
            o = get_object_or_404(Order, pk=P.get('id'), shop=shop)
            try:
                delivery.remit(o, request.user)
                messages.success(request, f'Espèces de {o.num} reçues du livreur : c’est noté.')
            except S.BnbError as e:
                messages.error(request, str(e))
        elif act in ('suspend', 'resume', 'code'):
            a = get_object_or_404(Agent, pk=P.get('id'), account=acct)
            code = ''
            if act == 'code':
                code = S.new_agent_code(a)
            else:
                a.status = 'suspendu' if act == 'suspend' else 'actif'
                if act == 'suspend':
                    a.online = False
                a.save()
            messages.success(request, f'{a.name} : {"nouveau code envoyé par SMS (" + code + ")" if act == "code" else "suspendu" if act == "suspend" else "réactivé"}.')
        return back(request, 'livreurs')
    mine, active, fleet, shops = _fleet(acct)
    if request.GET.get('carte') == '1':  # carte rafraîchie toutes les 8 secondes
        return render(request, 'bnb/partials/fleet.html', {'fleet': fleet, 'active': active, 'shops': shops})
    from .. import delivery
    for a in mine:
        a.st, a.cash = delivery.agent_stats(a), delivery.cash_held(a)
    return render(request, 'bnb/shop/livreurs.html', ctx(request, shop, agents=mine, active=active, veh=C.VEH, communes=C.COMMUNES,
                                                       fleet=fleet, shops=shops, to_receive=delivery.cash_to_receive(shop)))


def _fleet(acct):
    S.expire_offers()
    mine = list(acct.agents.all())
    active = list(Order.objects.filter(shop__account=acct, liv__in=C.ACTIVE_LIV).exclude(status='annulee').select_related('agent', 'shop'))
    fleet = mine + [o.agent for o in active if o.agent and o.agent.account_id != acct.id and o.agent not in mine]
    shops = list(acct.shops.exclude(type='depot'))
    return mine, active, fleet, shops


# ---------------------------------------------------------------- équipe

@shop_view('equipe')
def equipe(request, shop):
    pl = shop.account.plan
    if request.method == 'POST' and can_write(request, shop):
        P = request.POST
        act = P.get('act')
        try:
            if act == 'add':
                if pl.max_users and shop.team.count() >= pl.max_users:
                    raise S.BnbError('Limite d’utilisateurs du forfait atteinte.')
                role = P.get('role') if P.get('role') in ('gerant', 'caissier') else 'caissier'
                if not P.get('name', '').strip():
                    raise S.BnbError('Indiquez le nom du membre.')
                user = None
                if P.get('password'):
                    user = S.create_staff_login(P['name'], role, P.get('phone', ''), P['password'], kind='shop', account=shop.account, shop=shop)
                TeamMember.objects.create(shop=shop, name=P['name'].strip()[:160], role=role, phone=P.get('phone', '').strip()[:40], user=user)
                messages.success(request, f'{P["name"].strip()} ajouté à l’équipe.' + (' Il peut se connecter avec son téléphone et le mot de passe provisoire.' if user else ''))
            elif act == 'remove':
                m = get_object_or_404(TeamMember, pk=P.get('id'), shop=shop)
                if m.role == 'proprietaire':
                    raise S.BnbError('Le propriétaire ne peut pas être retiré.')
                if m.user:
                    m.user.is_active = False
                    m.user.save(update_fields=['is_active'])
                m.delete()
                messages.success(request, 'Membre retiré ; son accès est coupé.')
        except S.BnbError as e:
            messages.error(request, str(e))
        return back(request, 'equipe')
    return render(request, 'bnb/shop/equipe.html', ctx(request, shop, team=shop.team.select_related('user'), plan=pl))


# ---------------------------------------------------------------- forfait

@shop_view('forfait')
def forfait(request, shop):
    acct = shop.account
    if request.method == 'POST':
        try:
            plan = S.pay_plan(acct, request.POST.get('plan'), shop, request.user)
            messages.success(request, f'Forfait {plan.name} payé depuis le portefeuille : actif jusqu’au {timezone.localtime(acct.paid_until):%d/%m/%Y}.')
        except S.BnbError as e:
            messages.error(request, str(e))
        return back(request, 'forfait')
    used = acct.shops.exclude(status='refusee').count()
    return render(request, 'bnb/shop/forfait.html', ctx(request, shop, plans=Plan.objects.all(), sub=acct.sub_state(), used=used,
                                                      n_products=shop.products.count(), n_users=shop.team.count()))


# ---------------------------------------------------------------- paramètres

@shop_view('parametres')
def parametres(request, shop):
    if request.method == 'POST' and can_write(request, shop):
        P = request.POST
        if not P.get('name', '').strip() or len(digits(P.get('phone'))) < 9:
            messages.error(request, 'Indiquez le nom et un téléphone valide.')
        elif Shop.objects.filter(name__iexact=P['name'].strip()).exclude(pk=shop.pk).exists():
            messages.error(request, 'Un autre établissement porte déjà ce nom sur BNB.')
        else:
            shop.name = P['name'].strip()[:160]
            shop.phone = P['phone'].strip()[:40]
            shop.commune = P.get('commune') if P.get('commune') in C.COMMUNES else shop.commune
            shop.desc = P.get('desc', '').strip()[:600]
            shop.address = ' '.join(P.get('address', '').split())[:240]
            shop.hours = ' '.join(P.get('hours', '').split())[:160]
            shop.color = P.get('color', shop.color)[:9]
            shop.listed = P.get('listed') == '1' and not shop.is_depot
            shop.tva = P.get('tva') == '1'
            shop.pays = [x for x in P.getlist('pays') if x in dict(C.PAY_CHOICES)] or ['mobile']
            shop.zones = [x for x in P.getlist('zones') if x in C.COMMUNES]
            pos = geo.valid_kin(P.get('lat'), P.get('lng')) if P.get('lat') and P.get('lng') else None
            shop.lat, shop.lng = pos if pos else (None, None)
            shop.save()
            messages.success(request, 'Paramètres enregistrés.')
        return back(request, 'parametres')
    return render(request, 'bnb/shop/parametres.html', ctx(request, shop, communes=C.COMMUNES, paychoices=C.PAY_CHOICES))


# ---------------------------------------------------------------- garanties et SAV (électroménager, électronique)

@shop_view('commandes')
def shop_liv(request, shop, oid):
    """Bloc LivBNB d'une commande (état et carte), rafraîchi toutes les 6 secondes dans Commandes en ligne."""
    S.expire_offers()
    o = get_object_or_404(Order.objects.select_related('shop', 'agent'), pk=oid, shop=shop)
    return render(request, 'bnb/partials/shop_liv.html', {'o': o, 'actions': can_write(request, shop)})


@shop_view('sav')
def sav(request, shop):
    from urllib.parse import urlencode
    acct = shop.account
    if request.method == 'POST' and can_write(request, shop):
        act = request.POST.get('act')
        try:
            if act == 'open':
                w = Warranty.objects.filter(pk=request.POST.get('w'), shop__account=acct).first() if request.POST.get('w') else None
                r = S.repair_open(shop, request.POST, request.user, warranty=w)
                messages.success(request, f'{r.num} ouverte : {r.name}' + (' (sous garantie).' if r.under_warranty else ' (hors garantie).'))
            elif act == 'step':
                r = get_object_or_404(Repair, pk=request.POST.get('id'), shop=shop)
                r = S.repair_step(r, request.POST.get('k'), request.POST.get('note', ''), request.user, request.POST.get('new_serial', ''))
                messages.success(request, f'{r.num} : {dict(C.SAV_STATUS)[r.status].lower()}.')
            elif act == 'serial':
                w = get_object_or_404(Warranty, pk=request.POST.get('w'), shop__account=acct)
                S.warranty_set_serial(w, request.POST.get('serial', ''), request.user)
                messages.success(request, f'Numéro enregistré : {w.name}.')
        except S.BnbError as e:
            messages.error(request, str(e))
            if act == 'open':
                request.session['sav_form'] = {k: request.POST.get(k, '')[:400] for k in ('name', 'serial', 'client', 'phone', 'problem', 'quote')}
        else:
            request.session.pop('sav_form', None)
        url = reverse('bnb:shop_module', args=['sav'])
        q = {k: request.POST.get('back_' + k) for k in ('q', 'w', 'new') if request.POST.get('back_' + k)}
        if act == 'open' and not request.session.get('sav_form'):
            q.pop('w', None), q.pop('new', None)
        return redirect(url + ('?' + urlencode(q) if q else ''))
    q = request.GET.get('q', '').strip()
    today = timezone.localdate()
    allw = list(Warranty.objects.filter(shop__account=acct).select_related('shop', 'order', 'sale'))
    active = [w for w in allw if w.active(today)]
    soon = [w for w in active if (w.end - today).days <= 30]
    found = list(S.find_warranties(acct, q)[:40]) if q else sorted(allw, key=lambda w: w.created, reverse=True)[:10]
    wsel = Warranty.objects.filter(pk=request.GET.get('w'), shop__account=acct).select_related('shop').first() if request.GET.get('w') else None
    repairs = shop.repairs.select_related('warranty')
    open_r = list(repairs.filter(status__in=C.SAV_OPEN))
    done = list(repairs.exclude(status__in=C.SAV_OPEN)[:12])
    m30 = timezone.now() - timedelta(days=30)
    return render(request, 'bnb/shop/sav.html', ctx(request, shop, q=q, found=found, wsel=wsel, new=request.GET.get('new') == '1',
                                                  n_active=len(active), n_soon=len(soon), open_r=open_r, done=done,
                                                  n_done30=repairs.exclude(status__in=C.SAV_OPEN).filter(updated__gte=m30).count(),
                                                  form=request.session.pop('sav_form', None) or {}, today=today))


MODULES = {
    'tableau': tableau, 'commandes': commandes, 'caisse': caisse, 'articles': articles, 'transferts': transferts, 'fidelite': fidelite,
    'etabs': etabs, 'portefeuille': portefeuille, 'livreurs': livreurs, 'equipe': equipe, 'forfait': forfait, 'parametres': parametres,
    'sav': sav,
}

from . import shop_more as _more  # noqa: E402  (modules ajoutés : ils réutilisent ctx et back définis plus haut)

MODULES.update({'clients': _more.clients, 'gros': _more.gros, 'devis': _more.devis, 'appro': _more.appro, 'surmesure': _more.surmesure,
                'messages': _more.messages_view, 'avis': _more.avis, 'boost': _more.boost, 'rapports': _more.rapports})
