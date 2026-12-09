"""Pages publiques : Market, fiche article, vitrine, panier, commande, suivi, inscription, connexion."""
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Exists, OuterRef, Prefetch, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from .. import access
from .. import commerce as K
from .. import clients
from .. import constants as C
from .. import promos
from .. import documents as D
from .. import notify
from .. import services as S
from ..models import Message, Order, Photo, Product, Review, Shop, Variant
from ..utils import digits, intl_phone, login_key, norm, phone9, to_int, wa_app


def visible_shops():
    return [s for s in Shop.objects.filter(status='active', listed=True).exclude(type='depot').select_related('account__plan') if s.visible()]


def market_products(shop_ids):
    return (Product.objects.filter(shop_id__in=shop_ids, published=True, blocked=False)
            .select_related('shop').prefetch_related('variants', Prefetch('photos', queryset=Photo.objects.order_by('position', 'id'))))


def seg_of(p):
    return p.segment


def card_info(p):
    vs = list(p.variants.all())
    instock = [v for v in vs if v.qty > 0]
    sizes = []
    for v in instock:
        if v.size not in sizes:
            sizes.append(v.size)
    return {'p': p, 'min': p.min_price(), 'varies': p.varies(), 'stock': sum(v.qty for v in vs), 'sizes': ' · '.join(sizes),
            'gros': p.gros_min and p.shop.type in C.GROS_TYPES, 'promo': promos.card(p)}


def filters(request):
    g = request.GET
    return {k: g.get(k, '').strip() for k in ('q', 'seg', 'cat', 'commune', 'size', 'max', 'sort', 'shop', 'brand', 'cond')}


def _instock():
    return Exists(Variant.objects.filter(product=OuterRef('pk'), qty__gt=0))


def home(request):
    """Accueil du Market : contenu gardé 60 s en cache (le même pour tous les visiteurs, par langue)."""
    from django.core.cache import cache
    from django.utils.translation import get_language
    key = f'accueil:{get_language()}'
    d = cache.get(key)
    if d is None:
        d = _home_data()
        cache.set(key, d, 60)
    return render(request, 'bnb/market/home.html', dict(d, f={}))


def _home_data():
    shops = visible_shops()
    ids = [s.id for s in shops]
    base = Product.objects.filter(shop_id__in=ids, published=True, blocked=False)
    instock = market_products(ids).filter(_instock())
    mode = list(instock.exclude(kind__in=C.HW_KINDS).order_by('-wax', '-created')[:2])
    order = ['perceuse', 'brouette', 'ciment', 'tole', 'peinture']
    hw = sorted(instock.filter(kind__in=C.HW_KINDS)[:40], key=lambda p: order.index(p.kind) if p.kind in order else 9)
    pick = []
    for p in [mode[0] if mode else None, hw[0] if hw else None, mode[1] if len(mode) > 1 else None] + list(instock[:3]):
        if p and p not in pick:
            pick.append(p)
    counts = {}
    for r in base.values('seg', 'cat').annotate(n=Count('id')):
        counts[(r['seg'], r['cat'])] = r['n']
    rows = []
    for seg, name, sub in C.SEGMENTS:
        n = sum(v for (sg, _c), v in counts.items() if sg == seg)
        if not n:
            continue
        tiles = []
        for s2, k, label in C.MKNAV:
            c = counts.get((seg, k), 0) if s2 == seg else 0
            if c:
                kind, color = C.CAT_TILES[k]
                tiles.append({'k': k, 'label': label, 'n': c, 'art': {'id': 'ct' + k, 'kind': kind, 'color': color, 'wax': k == 'pagne'}})
        rows.append({'seg': seg, 'name': name, 'sub': sub, 'n': n, 'tiles': tiles})
    latest = list(market_products(ids).order_by('-created')[:12])
    per_shop = dict(base.values_list('shop_id').annotate(n=Count('id')))
    for s in shops:
        s.n_market = per_shop.get(s.id, 0)
    vis = {sh.id for sh in shops}
    spons, spons_shops = [], []
    for b in K.live_boosts():
        if b.shop_id not in vis:
            continue
        if b.product_id and b.product.published and not b.product.blocked:
            spons.append(card_info(b.product))
        elif not b.product_id and b.shop not in spons_shops:
            spons_shops.append(b.shop)
    return {'shops': shops, 'n_products': sum(per_shop.values()), 'n_communes': len({s.commune for s in shops}), 'pick': pick[:3],
            'rows': rows, 'latest': [card_info(p) for p in latest], 'spons': spons[:8], 'spons_shops': spons_shops[:4]}


PAGE_SIZE = 48


def search(qs, q):
    """Recherche sans accents ni majuscules, sur le nom, la description, la marque, la boutique, les couleurs et tailles.
    Chaque mot doit être trouvé. Sur PostgreSQL, une faute de frappe est tolérée (similarité de trigrammes, pg_trgm)."""
    words = [w for w in norm(q).split() if len(w) >= 2][:6]
    if not words:
        return qs
    exact = qs
    for w in words:
        exact = exact.filter(search_text__contains=w)
    from django.db import connection
    if connection.vendor != 'postgresql' or exact.exists():
        return exact
    from django.contrib.postgres.search import TrigramWordSimilarity
    return (qs.annotate(sim=TrigramWordSimilarity(' '.join(words), 'search_text')).filter(sim__gte=0.45).order_by('-sim'))


def catalogue(request):
    from django.core.paginator import Paginator
    f = filters(request)
    shops = visible_shops()
    ids = [s.id for s in shops]
    qs = market_products(ids)
    if f['shop']:
        qs = qs.filter(shop_id=f['shop'])
    if f['seg']:
        qs = qs.filter(seg=f['seg'])
    pool = qs  # tailles et marques proposées : celles du rayon choisi
    if f['cat']:
        qs = qs.filter(cat=f['cat'])
    if f['size']:
        qs = qs.filter(Exists(Variant.objects.filter(product=OuterRef('pk'), size=f['size'], qty__gt=0)))
    if f['commune']:
        qs = qs.filter(shop__commune=f['commune'])
    if f['max']:
        qs = qs.filter(price_min__lte=to_int(f['max'], 10 ** 9))
    if f['brand']:
        qs = qs.filter(brand__iexact=f['brand'].strip())
    if f['cond']:
        qs = qs.filter(condition=f['cond'])
    if f['q']:
        qs = search(qs, f['q'])
    if not (f['q'] and qs.query.order_by):
        qs = qs.order_by({'asc': 'price_min', 'desc': '-price_min'}.get(f['sort'], '-created'), 'id')
    # résultats et listes de filtres gardés 60 s par adresse et par langue : pages rapides même avec beaucoup de visiteurs
    import hashlib
    from django.core.cache import cache
    from django.template.loader import render_to_string
    from django.utils.safestring import mark_safe
    from django.utils.translation import get_language
    key = 'catalogue:' + hashlib.sha256(f'{get_language()}|{request.get_full_path()}'.encode()).hexdigest()
    got = cache.get(key)
    if got is None:
        page = Paginator(qs, PAGE_SIZE).get_page(request.GET.get('page'))
        keep = request.GET.copy()
        keep.pop('page', None)
        got = {'grid': render_to_string('bnb/market/_grid.html', {'items': [card_info(p) for p in page.object_list], 'page': page,
                                                                   'keep': keep.urlencode()}, request=request),
               'count': page.paginator.count,
               'sizes': sorted(set(Variant.objects.filter(product__in=pool.order_by().values('pk'), qty__gt=0).exclude(size='')
                                   .values_list('size', flat=True))),
               'brands': sorted({b.strip() for b in pool.exclude(brand='').values_list('brand', flat=True).distinct()}, key=norm)}
        cache.set(key, got, 60)
    cat_name = dict((k, n) for k, n, *_ in C.ALLCATS).get(f['cat'], '') if f['cat'] else ''
    return render(request, 'bnb/market/catalogue.html', {
        'f': f, 'grid': mark_safe(got['grid']), 'items': got['count'], 'count': got['count'],
        'sizes': got['sizes'], 'brands': got['brands'], 'conditions': C.CONDITIONS, 'segments': C.SEGMENTS, 'seg_name': C.SEG_NAME.get(f['seg'], ''),
        'communes': sorted({s.commune for s in shops}), 'cat_name': cat_name, 'shops': shops,
        'shop': next((s for s in shops if s.id == f['shop']), None),
    })


def product(request, pid):
    p = get_object_or_404(Product.objects.select_related('shop__account__plan').prefetch_related('variants', 'photos'), pk=pid)
    if not (p.published and not p.blocked and p.shop.visible()):
        raise Http404
    vs = list(p.variants.all())
    others = market_products([p.shop_id]).exclude(pk=p.pk)[:8]
    revs = Review.objects.filter(products=p, hidden=False).order_by('-created')
    avg, n = K.rating(Review.objects.filter(products=p))
    return render(request, 'bnb/market/product.html', {
        'p': p, 'variants': vs, 'photos': list(p.photos.all()), 'info': card_info(p), 'others': [card_info(x) for x in others],
        'gros': p.gros_min and p.shop.type in C.GROS_TYPES, 'f': {}, 'nav_seg': p.segment,
        'revs': revs[:12], 'avg': avg, 'nrev': n, 'rreasons': C.RREASONS, 'buyer': request.session.get('buyer') or {},
        'fav': _is_fav(request, p), 'sf': shop_facts(p.shop, p),
        'colors': sorted({v.color for v in vs if v.color and v.qty > 0}),
    })


def _is_fav(request, p):
    c = clients.current(request)
    return bool(c and c.favorites.filter(product=p).exists())


@require_POST
def product_ask(request, pid):
    """Question d'un visiteur à la boutique sur un article."""
    p = get_object_or_404(Product.objects.select_related('shop'), pk=pid, published=True, blocked=False)
    if access.throttle(request, 'ask', limit=6):
        messages.error(request, _('Trop de messages envoyés : réessayez dans une heure.'))
    else:
        try:
            m = K.ask(p.shop, p, request.POST.get('name', ''), request.POST.get('phone', ''), request.POST.get('text', ''))
            notify.event('question', shop=p.shop, msg=m)
            messages.success(request, f'Question envoyée à {p.shop.name}. La réponse arrive par SMS ou WhatsApp, et dans « Suivre une commande ».')
        except S.BnbError as e:
            messages.error(request, str(e))
    return redirect(reverse('bnb:product', args=[p.id]) + '#questions')


@require_POST
def product_report(request, pid):
    p = get_object_or_404(Product, pk=pid)
    if access.throttle(request, 'report', limit=5):
        messages.error(request, _('Trop de signalements envoyés : réessayez dans une heure.'))
    else:
        try:
            K.report_create(p, request.POST.get('reason', ''), request.POST.get('text', ''), request.POST.get('phone', ''))
            messages.success(request, _('Merci : l’équipe de modération BNB va vérifier cet article.'))
        except S.BnbError as e:
            messages.error(request, str(e))
    return redirect(reverse('bnb:product', args=[p.id]))


def shop_facts(s, product=None):
    """Tout ce qu'un client veut savoir sur l'établissement : contact, adresse, horaires, avis, livraison, paiements, retours."""
    avg, n = K.rating(s.reviews.all())
    pays = [name for k, name in C.PAY_CHOICES if s.accepts(k)]
    hello = f'Bonjour {s.name}, je vous contacte depuis Boutique nde Biso' + (f' au sujet de « {product.name} ».' if product else '.')
    return {
        'avg': avg, 'nrev': n, 'items': market_products([s.id]).count(),
        'delivered': Order.objects.filter(shop=s, status='livree').count(),
        'pays': pays, 'pickup': s.accepts('retrait'), 'cod': s.accepts('livraison'), 'mobile': s.accepts('mobile'),
        'zones': sorted(s.zones or []), 'tel': intl_phone(s.phone), 'wa': wa_app(s.phone, hello),
        'segments': [name for seg, name, sub in C.SEGMENTS if seg in s.segments],
        'located': s.lat is not None and s.lng is not None,
    }


def vitrine(request, sid):
    s = get_object_or_404(Shop.objects.select_related('account__plan'), pk=sid)
    if not s.visible():
        raise Http404
    items = sorted(market_products([s.id]), key=lambda p: p.created, reverse=True)
    facts = shop_facts(s)
    return render(request, 'bnb/market/shop.html', {'s': s, 'items': [card_info(p) for p in items], 'f': {}, 'avg': facts['avg'],
                                                    'nrev': facts['nrev'], 'sf': facts, 'revs': s.reviews.filter(hidden=False)[:6]})


# ---------------------------------------------------------------- panier

def _cart(request):
    c = request.session.get('cart')
    return c if isinstance(c, dict) else {}


def cart_lines(request):
    c = _cart(request)
    vs = Variant.objects.filter(id__in=[int(k) for k in c if k.isdigit()]).select_related('product__shop__account__plan')
    groups = {}
    for v in vs:
        q = int(c.get(str(v.id), 0))
        if q <= 0:
            continue
        p = v.product
        u, lp, plabel, _pr = promos.line_price(p, v, q, 'market')
        g = groups.setdefault(p.shop_id, {'shop': p.shop, 'lines': [], 'total': 0})
        g['lines'].append({'v': v, 'p': p, 'q': min(q, max(v.qty, 0)), 'want': q, 'u': u, 't': u * q, 'lp': lp, 'promo': plabel,
                           'ok': v.qty >= q and p.published and not p.blocked})
        g['total'] += u * q
    return list(groups.values())


def cart(request):
    if request.method == 'POST':
        c = _cart(request)
        act = request.POST.get('act')
        vid = str(to_int(request.POST.get('v')))
        q = to_int(request.POST.get('q'), 1)
        v = Variant.objects.filter(pk=vid).select_related('product__shop').first()
        if act == 'add' and v:
            if not (v.product.published and not v.product.blocked and v.product.shop.visible()):
                messages.error(request, _('Cet article n’est plus disponible.'))
            elif v.qty <= 0:
                messages.error(request, _('Cette taille est en rupture de stock.'))
            else:
                c[vid] = min(v.qty, int(c.get(vid, 0)) + max(1, q))
                messages.success(request, f'{v.product.name} ({v.label}) ajouté au panier.')
        elif act == 'set' and v:
            if q <= 0:
                c.pop(vid, None)
            else:
                c[vid] = min(q, max(v.qty, 1))
        elif act == 'del':
            c.pop(vid, None)
        request.session['cart'] = c
        nxt = request.POST.get('next')
        if nxt and url_has_allowed_host_and_scheme(nxt, {request.get_host()}):
            return redirect(nxt)
        return redirect('bnb:cart')
    groups = cart_lines(request)
    return render(request, 'bnb/market/cart.html', {'groups': groups, 'total': sum(g['total'] for g in groups), 'f': {}})


def checkout(request):
    groups = cart_lines(request)
    if not groups:
        return redirect('bnb:cart')
    co = request.session.get('buyer') or {}
    client = clients.current(request)
    if client and not co:
        a = client.addresses.first()
        co = {'name': client.name, 'phone': client.phone_display, 'commune': a.commune if a else '', 'addr': a.addr if a else '',
              'lat': a.lat or '' if a else '', 'lng': a.lng or '' if a else ''}
    if request.method == 'POST':
        P = request.POST
        co = {'name': P.get('name', '').strip(), 'phone': P.get('phone', '').strip(), 'commune': P.get('commune', ''), 'addr': P.get('addr', '').strip(),
              'lat': P.get('lat', '').strip()[:20], 'lng': P.get('lng', '').strip()[:20], 'pay_phone': P.get('pay_phone', '').strip()[:30],
              'op': P.get('op', '')[:20]}
        request.session['buyer'] = co
        lines = [(int(k), int(q)) for k, q in _cart(request).items() if k.isdigit()]
        try:
            if P.get('cgv') != '1':
                raise S.BnbError(_('Acceptez les conditions générales de vente pour commander.'))
            co['terms'] = C.TERMS_VERSION
            from django.utils.translation import get_language
            co['lang'] = (get_language() or 'fr')[:2]
            orders = S.place_orders(lines, co, P.get('pay', ''), P.get('op', ''), promo_code=P.get('promo', ''))
        except S.BnbError as e:
            messages.error(request, str(e))
        else:
            if orders[0].payment_id:
                request.session['payments'] = ((request.session.get('payments') or []) + [orders[0].payment_id])[-10:]
            if client and P.get('save_addr') == '1' and co['addr'] and not client.addresses.filter(addr__iexact=co['addr']).exists():
                try:
                    clients.add_address(client, 'Adresse', co['commune'], co['addr'])
                except S.BnbError:
                    pass
            if client and not client.name:
                client.name = co['name'][:160]
                client.save(update_fields=['name'])
            request.session['cart'] = {}
            request.session['placed'] = [o.id for o in orders]
            _verify(request, co['phone'])  # l'acheteur suit tout de suite sa commande, sans code
            return redirect('bnb:thanks')
    pays = set(['mobile', 'livraison', 'retrait'])
    for g in groups:
        pays &= set(g['shop'].pays or ['mobile', 'livraison', 'retrait'])
    fees = _fees(groups, co)
    total = sum(g['total'] for g in groups)
    return render(request, 'bnb/market/checkout.html', {
        'groups': groups, 'total': total, 'fees': fees, 'grand': total + fees, 'co': co, 'communes': C.COMMUNES, 'ops': C.OPS,
        'pays': [(k, n) for k, n in C.PAY_CHOICES if k in pays], 'f': {}, 'client': client,
        'addresses': client.addresses.all() if client else [],
    })


def _fees(groups, co):
    """Frais de livraison de chaque boutique du panier vers l'adresse du client (distance par la route)."""
    from decimal import Decimal
    from .. import delivery
    tot = Decimal('0')
    for g in groups:
        bulky = any(x['p'].bulky for x in g['lines'])
        g['fee'], g['km'] = delivery.fee(g['shop'], co.get('commune') or 'Gombe', co.get('lat'), co.get('lng'), bulky)
        tot += g['fee']
    return tot


def checkout_fees(request):
    """Frais recalculés quand le client change de commune ou partage sa position (page de commande)."""
    groups = cart_lines(request)
    co = {'commune': request.GET.get('commune', '') if request.GET.get('commune') in C.COMMUNES else 'Gombe',
          'lat': request.GET.get('lat', '')[:20], 'lng': request.GET.get('lng', '')[:20]}
    fees = _fees(groups, co)
    total = sum(g['total'] for g in groups)
    from ..utils import fmt_money
    return JsonResponse({'groups': [{'shop': g['shop'].id, 'fee': fmt_money(g['fee']), 'km': f"{g['km']:.1f}".replace('.', ',')} for g in groups],
                         'fees': fmt_money(fees), 'total': fmt_money(total), 'grand': fmt_money(total + fees)})


def thanks(request):
    from .. import payments
    from ..pawapay import OPERATOR_OF
    ids = request.session.get('placed') or []
    orders = list(Order.objects.filter(id__in=ids).select_related('shop', 'payment'))
    if not orders:
        return redirect('bnb:market')
    p, pending, failed = orders[0].payment, None, None
    if p:
        p = payments.refresh(p)
        if p.is_open:
            pending = p
            p.provider_name, p.phone_masked = OPERATOR_OF.get(p.provider, 'Mobile Money'), payments.masked(p.phone)
        elif p.status in ('echoue', 'rejete'):
            failed = p
        orders = list(Order.objects.filter(id__in=ids).select_related('shop'))
    return render(request, 'bnb/market/thanks.html', {'orders': orders, 'pending': pending, 'failed': failed, 'f': {}})


# ---------------------------------------------------------------- suivi client

def _track_orders(phone):
    d = phone9(phone)
    if len(d) < 9:
        return []
    S.expire_offers()
    out = []
    for o in Order.objects.filter(customer_phone__endswith=d[-4:]).select_related('shop', 'agent').prefetch_related('items').order_by('-created')[:30]:
        if phone9(o.customer_phone) == d:
            out.append(o)
    return out


def _loyalty(phone):
    from ..models import LoyaltyMember
    d = phone9(phone)
    if len(d) < 9:
        return []
    out = []
    for m in LoyaltyMember.objects.filter(phone9=d, points__gt=0).select_related('account__plan'):
        a = m.account
        if a.loyalty_on():
            pts, disc = S.ly_redeem(a, m.points, 10 ** 9)
            out.append({'m': m, 'a': a, 'disc': disc, 'left': a.ly_block - (m.points % a.ly_block) if a.ly_block else 0,
                        'shops': ', '.join(s.name for s in a.shops.exclude(type='depot'))})
    return out


def _verified(request, phone):
    return phone9(phone) in (request.session.get('verified') or [])


def _verify(request, phone):
    v = request.session.get('verified') or []
    if phone9(phone) not in v:
        request.session['verified'] = (v + [phone9(phone)])[-5:]
    request.session['track'] = phone


def track(request):
    from django.core.cache import cache
    import secrets
    if request.method == 'POST':  # code reçu par SMS ou WhatsApp
        phone = request.POST.get('tel', '')
        key = f'otp:{phone9(phone)}'
        d = cache.get(key) or {}
        if d and d.get('tries', 0) < 5 and secrets.compare_digest(str(d.get('code')), request.POST.get('code', '').strip()):
            cache.delete(key)
            _verify(request, phone)
            return redirect('bnb:track')
        if d:
            d['tries'] = d.get('tries', 0) + 1
            cache.set(key, d, 600)
        messages.error(request, _('Code incorrect ou expiré. Vérifiez le dernier message reçu, ou demandez un nouveau code.'))
        return render(request, 'bnb/market/track.html', {'phone': phone, 'ask_code': True, 'f': {}})
    phone = request.GET.get('tel') or request.session.get('track', '')
    if request.GET.get('tel'):
        # le suivi exige toujours le code reçu sur ce numéro : personne ne voit les commandes (nom, adresse) d'un autre
        if not _verified(request, phone):
            if len(phone9(phone)) < 9:
                messages.error(request, _('Numéro de téléphone invalide.'))
                return render(request, 'bnb/market/track.html', {'phone': '', 'orders': [], 'f': {}})
            if access.throttle(request, 'otp', limit=5):
                messages.error(request, _('Trop de codes demandés : réessayez dans une heure.'))
            else:
                code = f'{secrets.randbelow(1000000):06d}'
                n = notify.send(phone, f'BNB : votre code de suivi est {code}. Il expire dans 10 minutes. Ne le donnez à personne.', 'code',
                                secret=code)
                if n and n.status == 'envoye':
                    cache.set(f'otp:{phone9(phone)}', {'code': code, 'tries': 0}, 600)
                else:
                    messages.error(request, _('Le code n’a pas pu être envoyé par SMS ou WhatsApp. Réessayez dans un instant.'))
            return render(request, 'bnb/market/track.html', {'phone': phone, 'ask_code': True, 'f': {}})
    orders = _track_orders(phone)
    for o in orders:
        o.can_review = o.status == 'livree' and not Review.objects.filter(order=o).exists()
        o.can_dispute = K.can_dispute(o)
        o.can_rate_agent = o.liv == 'validee' and o.agent_id and not o.agent_stars
        o.disp = list(o.disputes.all())
    d = phone9(phone)
    threads = {}
    if len(d) >= 9:
        for m in Message.objects.filter(thread__endswith=':' + d).select_related('shop', 'product').order_by('created'):
            threads.setdefault(m.thread, {'shop': m.shop, 'msgs': []})['msgs'].append(m)
    return render(request, 'bnb/market/track.html', {'phone': phone, 'orders': orders, 'loyalty': _loyalty(phone), 'f': {},
                                                     'flow': ['nouvelle', 'confirmee', 'expediee', 'livree'], 'threads': list(threads.values()),
                                                     'dreasons': C.DREASONS, 'dispute_days': C.DISPUTE_DAYS})


@require_POST
def track_review(request, oid):
    o = get_object_or_404(Order.objects.select_related('shop'), pk=oid)
    phone = request.session.get('track', '')
    if access.throttle(request, 'review', limit=10):
        messages.error(request, _('Trop d’envois : réessayez dans une heure.'))
    else:
        try:
            K.review_create(o, phone, request.POST.get('stars'), request.POST.get('text', ''))
            messages.success(request, f'Merci pour votre avis sur {o.shop.name} !')
        except S.BnbError as e:
            messages.error(request, str(e))
    return redirect('bnb:track')


@require_POST
def track_dispute(request, oid):
    o = get_object_or_404(Order.objects.select_related('shop'), pk=oid)
    phone = request.session.get('track', '')
    if access.throttle(request, 'dispute', limit=5):
        messages.error(request, _('Trop d’envois : réessayez dans une heure.'))
    else:
        try:
            dsp = K.dispute_open(o, phone, request.POST.get('reason', ''), request.POST.get('text', ''))
            notify.event('dispute_open', dispute=dsp)
            messages.success(request, _('Réclamation envoyée : le support BNB l’examine et vous répond par SMS ou WhatsApp.'))
        except S.BnbError as e:
            messages.error(request, str(e))
    return redirect('bnb:track')


def demo(request):
    """« Vendre sur BNB » : demande de démonstration par un commerçant."""
    if request.method == 'POST':
        if access.throttle(request, 'demo', limit=4):
            messages.error(request, _('Trop de demandes envoyées : réessayez dans une heure.'))
        else:
            try:
                d = K.demo_create(request.POST)
                messages.success(request, f'Merci {d.name} : l’équipe BNB vous rappelle au {d.phone} pour vous présenter BNB.')
                return redirect('bnb:demo')
            except S.BnbError as e:
                messages.error(request, str(e))
    types = [(k, v) for k, v in C.ETYPES.items() if k != 'depot']
    return render(request, 'bnb/market/demo.html', {'f': {}, 'types': types, 'sizes': C.DSIZES, 'countries': C.COUNTRIES, 'data': request.POST})


def track_fragment(request, oid):
    """Bloc de suivi d'une commande, rechargé toutes les 5 secondes par la page."""
    phone = request.session.get('track', '')
    o = get_object_or_404(Order.objects.select_related('shop', 'agent'), pk=oid)
    if phone9(o.customer_phone) != phone9(phone):
        raise Http404
    S.expire_offers()
    o.refresh_from_db()
    return render(request, 'bnb/partials/track_liv.html', {'o': o})


@require_POST
def track_rate(request, oid):
    """Note du livreur par le client (une fois la livraison validée)."""
    from .. import delivery
    o = get_object_or_404(Order.objects.select_related('agent'), pk=oid)
    try:
        delivery.rate_agent(o, request.session.get('track', ''), request.POST.get('stars'), request.POST.get('text', ''))
        messages.success(request, f'Merci : votre note aide BNB à suivre la qualité de {o.agent.name}.')
    except S.BnbError as e:
        messages.error(request, str(e))
    return redirect('bnb:track')


@require_POST
def track_code(request, oid):
    """Nouveau code de remise envoyé au client (SMS perdu, ou code bloqué après des erreurs)."""
    from .. import delivery
    phone = request.session.get('track', '')
    o = get_object_or_404(Order, pk=oid)
    if phone9(o.customer_phone) != phone9(phone) or not _verified(request, phone):
        raise Http404
    if o.liv not in ('enroute', 'recue'):
        messages.error(request, _('Le livreur n’a pas votre colis en ce moment.'))
    elif access.throttle(request, 'code-remise', limit=3):
        messages.error(request, _('Trop de codes demandés : réessayez dans une heure.'))
    else:
        n = delivery.send_handover_code(o)
        if n and n.status == 'envoye':
            messages.success(request, _('Nouveau code de remise envoyé par SMS. L’ancien ne marche plus.'))
        else:
            messages.error(request, _('Le SMS n’a pas pu partir : réessayez dans un instant.'))
    return redirect('bnb:track')


@require_POST
def track_received(request, oid):
    phone = request.session.get('track', '')
    o = get_object_or_404(Order, pk=oid)
    if phone9(o.customer_phone) != phone9(phone):
        raise Http404
    try:
        S.client_confirm(o)
        messages.success(request, _('Merci ! Le livreur va valider la livraison, puis BNB confirmera la transaction.'))
    except S.BnbError as e:
        messages.error(request, str(e))
    return redirect('bnb:track')


# ---------------------------------------------------------------- inscription d'une boutique

REG_KEY = 'inscription-code:{}'


@require_POST
def register_code(request):
    """Code envoyé par SMS au téléphone du responsable avant la création de la boutique (vérification du numéro)."""
    from django.core.cache import cache
    import secrets
    phone = request.POST.get('phone', '')
    if len(phone9(phone)) < 9:
        return JsonResponse({'ok': False, 'message': 'Indiquez d’abord un numéro de téléphone valide.'}, status=400)
    if access.throttle(request, 'inscription-code', 5):
        return JsonResponse({'ok': False, 'message': 'Trop de codes demandés : réessayez dans une heure.'}, status=429)
    code = f'{secrets.randbelow(1000000):06d}'
    n = notify.send(phone, f'BNB : votre code pour créer votre boutique est {code}. Il expire dans 15 minutes.', 'code_inscription', secret=code)
    if not n or n.status != 'envoye':
        return JsonResponse({'ok': False, 'message': 'Le SMS n’a pas pu être envoyé. Vérifiez le numéro et réessayez.'}, status=502)
    cache.set(REG_KEY.format(phone9(phone)), {'code': code, 'tries': 0}, 900)
    return JsonResponse({'ok': True, 'message': 'Code envoyé par SMS : saisissez-le ci-dessus.'})


def _phone_code_ok(phone, code):
    from django.core.cache import cache
    import secrets
    key = REG_KEY.format(phone9(phone))
    d = cache.get(key) or {}
    if d and d.get('tries', 0) < 5 and secrets.compare_digest(str(d.get('code')), (code or '').strip()):
        cache.delete(key)
        return True
    if d:
        d['tries'] = d.get('tries', 0) + 1
        cache.set(key, d, 900)
    return False


def register(request):
    data = {}
    if request.method == 'POST':
        P = request.POST
        data = {k: P.get(k, '').strip() for k in ('name', 'owner', 'phone', 'commune', 'type', 'sector', 'plan', 'desc', 'color')}
        data['pays'] = P.getlist('pays')
        if P.get('password') != P.get('password2'):
            messages.error(request, _('Les deux mots de passe ne correspondent pas.'))
        elif P.get('cgu') != '1':
            messages.error(request, _('Acceptez les conditions des vendeurs pour créer la boutique.'))
        elif not _phone_code_ok(data['phone'], P.get('phone_code', '')):
            messages.error(request, _('Code de vérification du téléphone incorrect ou expiré : touchez « Recevoir le code ».'))
        elif access.throttle(request, 'inscription', 12, 3600):
            messages.error(request, _('Trop d’inscriptions depuis cette connexion : réessayez dans une heure.'))
        else:
            data.update(terms=C.TERMS_VERSION, phone_verified=True)  # conditions acceptées, téléphone vérifié par SMS
            try:
                files = []
                for kind, _n, _sc in C.DOC_KINDS:  # vérifiés avant toute création : un fichier refusé n'ouvre pas de compte
                    for f in request.FILES.getlist('doc_' + kind)[:3 if kind == 'autre' else 1]:
                        files.append((kind,) + D.read_upload(f))
                user, shop = S.register(data, P.get('password', ''), files)
            except S.BnbError as e:
                messages.error(request, str(e))
            else:
                login(request, user)
                request.session['shop_id'] = shop.id
                miss = D.missing(shop)
                messages.success(request, f'{shop.name} est créée. BNB la valide en trois étapes ; ajoutez déjà vos articles.'
                                 + (f' Documents encore à joindre : {", ".join(miss)}.' if miss else ' Vos documents sont chiffrés et transmis à l’équipe de validation.'))
                return redirect('bnb:shop')
    from ..models import Plan
    return render(request, 'bnb/market/register.html', {
        'd': data, 'communes': C.COMMUNES, 'types': C.TYPES, 'sectors': C.SECTORS, 'plans': Plan.objects.all(), 'kyc': C.KYC,
        'doc_kinds': [(k, n, sc, k in C.KYC_DOCS) for k, n, sc in C.DOC_KINDS], 'doc_formats': C.DOC_FORMATS, 'doc_accept': C.DOC_ACCEPT,
        'palette': C.PALETTE, 'paychoices': C.PAY_CHOICES, 'f': {},
    })


# ---------------------------------------------------------------- connexion

def _terms_ctx():
    from ..models import PlatformConfig
    return {'f': {}, 'c': PlatformConfig.cached(), 'dispute_days': C.DISPUTE_DAYS, 'recover_pct': C.RECOVER_PCT,
            'version': C.TERMS_VERSION, 'offer_min': C.OFFER_SECONDS // 60}


def cgv(request):
    return render(request, 'bnb/market/cgv.html', _terms_ctx())


def cgu(request):
    return render(request, 'bnb/market/cgu.html', _terms_ctx())


def privacy(request):
    return render(request, 'bnb/market/confidentialite.html', {'f': {}})


def login_view(request):
    space = request.GET.get('espace') or request.POST.get('espace') or 'boutique'
    nxt = request.GET.get('next') or request.POST.get('next') or ''
    if request.method == 'POST':
        key = login_key(request.POST.get('login', ''))
        if access.too_many(request, key):
            messages.error(request, _('Trop d’essais : réessayez dans 10 minutes.'))
        else:
            user = authenticate(request, username=key, password=request.POST.get('password', ''))
            if not user:
                access.failed(request, key)
                messages.error(request, _('Identifiant ou mot de passe incorrect.'))
            elif space == 'console' and user.kind != 'admin':
                messages.error(request, _('Ce compte n’a pas accès à la Console BNB.'))
            else:
                from . import securite
                access.cleared(request, key)
                if user.totp_on:  # double vérification : code de l'application avant d'ouvrir la session
                    return securite.start_second_step(request, user, nxt)
                return securite.finish_login(request, user, nxt)
    return render(request, 'bnb/market/login.html', {'space': space, 'next': nxt})


@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, _('Vous êtes déconnecté.'))
    return redirect('bnb:market')


@login_required
def password_view(request):
    if request.method == 'POST':
        P = request.POST
        u = request.user
        if not u.check_password(P.get('old', '')):
            messages.error(request, _('Mot de passe actuel incorrect.'))
        elif len(P.get('new', '')) < 8:
            messages.error(request, _('Le nouveau mot de passe doit contenir au moins 8 caractères.'))
        elif P.get('new') != P.get('new2'):
            messages.error(request, _('Les deux nouveaux mots de passe ne correspondent pas.'))
        else:
            u.set_password(P['new'])
            u.save()
            update_session_auth_hash(request, u)
            messages.success(request, _('Mot de passe changé.'))
            return redirect('bnb:console' if u.kind == 'admin' else 'bnb:shop')
    return render(request, 'bnb/market/password.html', {})


def manifest(request):
    from django.templatetags.static import static
    import json
    data = {
        'name': 'LivBNB Tracker', 'short_name': 'LivBNB', 'description': 'Application des livreurs Boutique nde Biso.', 'lang': 'fr',
        'start_url': '/livbnb/', 'scope': '/', 'display': 'standalone', 'orientation': 'portrait',
        'background_color': '#232a36', 'theme_color': '#232a36',
        'icons': [{'src': static('bnb/icons/livbnb-192.png'), 'sizes': '192x192', 'type': 'image/png'},
                  {'src': static('bnb/icons/livbnb-512.png'), 'sizes': '512x512', 'type': 'image/png'},
                  {'src': static('bnb/icons/livbnb-maskable-512.png'), 'sizes': '512x512', 'type': 'image/png', 'purpose': 'maskable'}],
    }
    return HttpResponse(json.dumps(data, ensure_ascii=False), content_type='application/manifest+json')


def service_worker(request):
    js = """/* LivBNB et caisse : démarrage rapide. Les données passent toujours par le réseau ; seule la page de la caisse
   est gardée pour pouvoir vendre sans connexion (les ventes sont envoyées au retour du réseau). */
self.addEventListener('install',e=>self.skipWaiting());
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
self.addEventListener('message',e=>{if(e.data==='oublier')caches.delete('bnb-caisse-v1')});
self.addEventListener('fetch',e=>{const u=new URL(e.request.url);if(e.request.method!=='GET'||u.origin!==location.origin)return;
if(e.request.mode==='navigate'&&u.pathname==='/boutique/caisse/'){e.respondWith(fetch(e.request).then(n=>{if(n.ok&&!n.redirected){const k=n.clone();caches.open('bnb-caisse-v1').then(c=>c.put('/boutique/caisse/',k))}return n}).catch(()=>caches.open('bnb-caisse-v1').then(c=>c.match('/boutique/caisse/'))));return}
if(!u.pathname.startsWith('/static/'))return;
e.respondWith(caches.open('bnb-static-v1').then(c=>c.match(e.request).then(r=>r||fetch(e.request).then(n=>{if(n.ok)c.put(e.request,n.clone());return n}))))});"""
    r = HttpResponse(js, content_type='application/javascript')
    r['Service-Worker-Allowed'] = '/'
    r['Cache-Control'] = 'no-cache'
    return r
