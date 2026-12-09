"""Promotions : réductions automatiques (soldes, lots) et codes promo, au Market et en caisse.

Le prix est toujours recalculé par le serveur ; une promotion ne s'applique que pendant ses dates, sur son canal
(Market, caisse ou les deux) et aux articles visés (catégories ou articles choisis, sinon tout l'établissement)."""
from decimal import ROUND_HALF_UP, Decimal

from django.core.cache import cache
from django.db.models import F
from django.utils import timezone

from .models import Promo
from .utils import fmt_money

CENT = Decimal('0.01')


class PromoError(Exception):
    pass


def _q(v):
    return Decimal(v).quantize(CENT, rounding=ROUND_HALF_UP)


_LOCAL = {}


def _all(shop_id):
    """Promotions actives de l'établissement, gardées 30 secondes en cache partagé (vidées à chaque modification)
    et 5 secondes dans le processus : une page de 48 articles ne relit pas le cache 48 fois."""
    import time
    hit = _LOCAL.get(shop_id)
    if hit and time.monotonic() - hit[0] < 5:
        return hit[1]
    key = f'promos:{shop_id}'
    data = cache.get(key)
    if data is None:
        today = timezone.localdate()
        data = []
        for p in Promo.objects.filter(shop_id=shop_id, active=True, start__lte=today, end__gte=today).prefetch_related('products'):
            if p.max_uses and p.uses >= p.max_uses:
                continue
            p.pids = {x.id for x in p.products.all()}
            data.append(p)
        cache.set(key, data, 30)
    _LOCAL[shop_id] = (time.monotonic(), data)
    return data


def forget(shop_id):
    cache.delete(f'promos:{shop_id}')
    _LOCAL.pop(shop_id, None)


def applies(p, product):
    pids = getattr(p, 'pids', None)
    if pids is None:
        pids = set(p.products.values_list('id', flat=True))
    if not p.cats and not pids:
        return True
    return product.cat in (p.cats or []) or product.id in pids


def automatic(shop_id, channel):
    return [p for p in _all(shop_id) if not p.code and p.channel in ('tous', channel)]


def _price_with(p, base, q):
    if p.kind == 'pct':
        return _q(base * (1 - p.value / 100))
    if p.kind == 'montant':
        return max(_q(base - p.value), Decimal('0'))
    group = p.buy + int(p.value)
    free = (q // group) * int(p.value) if group and q else 0
    return _q(base * (q - free) / q) if free else base


def line_price(product, v, q, channel):
    """(prix unitaire payé, prix avant promotion ou None, libellé, promotion) pour q pièces."""
    base = product.unit_price(v, q)
    best, best_u = None, base
    for p in automatic(product.shop_id, channel):
        if applies(p, product):
            u = _price_with(p, base, q)
            if u < best_u:
                best, best_u = p, u
    return best_u, (base if best else None), (best.label if best else ''), best


def card(product, channel='market'):
    """Promotion à afficher sur la vignette d'un article : ancien prix barré ou mention du lot."""
    vs = list(product.variants.all())
    v = min(vs, key=lambda x: product.vprice(x)) if vs else None
    base = product.vprice(v) if v is not None else product.price
    for p in automatic(product.shop_id, channel):
        if applies(p, product):
            if p.kind == 'lot':
                return {'label': p.label, 'old': None, 'new': None}
            return {'label': p.label, 'old': base, 'new': _price_with(p, base, 1)}
    return None


def code_discount(shop, code, lines, channel):
    """Réduction d'un code promo sur un ticket ou une commande. lines : [(produit, total de la ligne)].
    Renvoie (promotion, réduction) ou lève PromoError."""
    code = (code or '').strip().upper()
    if not code:
        return None, Decimal('0')
    p = Promo.objects.filter(shop=shop, code__iexact=code).first()
    if not p or not p.live():
        raise PromoError(f'Code promo « {code} » inconnu ou expiré pour {shop.name}.')
    if p.channel not in ('tous', channel):
        raise PromoError(f'Le code {code} est valable ' + ('en boutique seulement.' if p.channel == 'caisse' else 'sur le Market seulement.'))
    eligible = sum((t for prod, t in lines if applies(p, prod)), Decimal('0'))
    total = sum((t for _, t in lines), Decimal('0'))
    if not eligible:
        raise PromoError(f'Le code {code} ne s’applique à aucun article de ce panier.')
    if p.min_amount and total < p.min_amount:
        raise PromoError(f'Le code {code} demande un achat d’au moins {fmt_money(p.min_amount)}.')
    disc = _q(eligible * p.value / 100) if p.kind == 'pct' else min(_q(p.value), eligible)
    return p, disc


def record(promo, given):
    if promo is None:
        return
    Promo.objects.filter(pk=promo.pk).update(uses=F('uses') + 1, given=F('given') + _q(given))
    forget(promo.shop_id)
