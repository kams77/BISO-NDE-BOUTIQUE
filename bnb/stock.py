"""Inventaire physique et corrections de stock motivées (casse, vol, perte, inventaire…), toujours tracées."""
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from . import constants as C
from .models import StockAdjust, StockCount, StockCountLine, Variant
from .services import BnbError, audit
from .utils import fmt_money, to_int


def _value(v, delta):
    unit = v.cost if v.cost is not None else v.product.vprice(v)
    return (unit or 0) * abs(delta)


def adjust(shop, variant_id, delta, reason, note, user, count=None):
    delta = to_int(delta, 0)
    if not delta:
        raise BnbError('Indiquez la quantité à ajouter (+) ou à retirer (−).')
    if reason not in dict(C.ADJUST_REASONS):
        raise BnbError('Choisissez le motif de la correction.')
    if reason in ('vol', 'perte', 'casse', 'perime', 'don', 'retour_fournisseur') and delta > 0:
        delta = -delta  # une perte retire toujours du stock
    with transaction.atomic():
        v = Variant.objects.select_for_update().select_related('product').filter(pk=variant_id, product__shop=shop).first()
        if not v:
            raise BnbError('Article introuvable dans cet établissement.')
        if v.qty + delta < 0 and reason != 'inventaire':
            raise BnbError(f'Il ne reste que {v.qty} en stock : {v.product.name} ({v.label}).')
        Variant.objects.filter(pk=v.pk).update(qty=F('qty') + delta)
        a = StockAdjust.objects.create(shop=shop, variant=v, name=f'{v.product.name} · {v.label}'[:240], delta=delta, reason=reason,
                                       note=(note or '').strip()[:200], value=_value(v, delta), count=count, by=user.label if user else '')
    if not count:
        audit(user, 'Correction de stock', shop.name, f'{a.name} : {delta:+d} ({dict(C.ADJUST_REASONS)[reason]}) · {fmt_money(a.value)}')
    return a


def start(shop, cat, user):
    if StockCount.objects.filter(shop=shop, status='en_cours').exists():
        raise BnbError('Un inventaire est déjà en cours : terminez-le ou annulez-le.')
    vs = Variant.objects.filter(product__shop=shop).select_related('product')
    if cat:
        vs = vs.filter(product__cat=cat)
    vs = list(vs)
    if not vs:
        raise BnbError('Aucun article à compter.')
    n = StockCount.objects.filter(shop=shop).count() + 1
    c = StockCount.objects.create(shop=shop, num=f'INV-{n:04d}', cat=cat or '', created_by=user.label if user else '')
    StockCountLine.objects.bulk_create([StockCountLine(count=c, variant=v, expected=v.qty) for v in vs])
    audit(user, 'Inventaire commencé', shop.name, f'{c.num} · {len(vs)} versions à compter')
    return c


def save(count, data):
    if count.status != 'en_cours':
        raise BnbError('Cet inventaire est terminé.')
    n = 0
    for line in count.lines.all():
        raw = data.get(f'c_{line.id}')
        if raw is None:
            continue
        raw = str(raw).strip()
        val = None if raw == '' else max(0, to_int(raw, 0))
        if val != line.counted:
            line.counted = val
            line.save(update_fields=['counted'])
            n += 1
    return n


def validate(count, user):
    """Les écarts comptés deviennent des corrections « inventaire ». Les ventes faites pendant le comptage sont gardées."""
    if count.status != 'en_cours':
        raise BnbError('Cet inventaire est terminé.')
    lines = list(count.lines.select_related('variant__product'))
    if any(line.counted is None for line in lines):
        missing = sum(1 for line in lines if line.counted is None)
        raise BnbError(f'{missing} version(s) pas encore comptée(s) : saisissez 0 si l’article est absent.')
    total = 0
    with transaction.atomic():
        for line in lines:
            if line.diff:
                a = adjust(count.shop, line.variant_id, line.diff, 'inventaire', count.num, user, count=count)
                total += a.value if a.delta < 0 else -a.value
        count.status, count.validated_at, count.validated_by = 'valide', timezone.now(), user.label if user else ''
        count.save()
    n = sum(1 for line in lines if line.diff)
    audit(user, 'Inventaire validé', count.shop.name, f'{count.num} · {n} écart(s), valeur manquante {fmt_money(total)}')
    return n


def cancel(count, user):
    if count.status != 'en_cours':
        raise BnbError('Cet inventaire est terminé.')
    count.status = 'annule'
    count.save(update_fields=['status'])
    audit(user, 'Inventaire annulé', count.shop.name, count.num)
