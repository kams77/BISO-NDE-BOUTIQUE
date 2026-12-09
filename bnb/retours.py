"""Retours et échanges : remboursement, avoir (bon d'achat) ou échange immédiat, avec remise en stock."""
import secrets
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from . import constants as C
from . import notify
from .models import Order, Return, ReturnLine, Sale, StoreCredit, Variant, Warranty
from .services import BnbError, audit
from .models import split_serials
from .utils import fmt_money, r2, to_int


def find(shop, q):
    """Ticket de caisse (6 derniers caractères, ex. 4F2A9C) ou commande du Market (BNB-1001)."""
    q = (q or '').strip().upper().lstrip('N°').strip()
    if len(q) < 3:
        return None
    if q.startswith('BNB-'):
        return Order.objects.filter(shop=shop, num__iexact=q, status='livree').first()
    return (Sale.objects.filter(shop=shop, id__iexact=q).first()
            or Sale.objects.filter(shop=shop, id__iendswith=q).order_by('-created').first())


def items(src):
    """Lignes encore retournables : quantité vendue moins les retours déjà faits."""
    done = {}
    for r in ReturnLine.objects.filter(ret__sale=src) if isinstance(src, Sale) else ReturnLine.objects.filter(ret__order=src):
        k = (r.name, r.unit_price)
        done[k] = done.get(k, 0) + r.qty
    out = []
    for it in src.items.select_related('product'):
        label = f'{it.name} · {it.size}' if it.size else it.name
        left = it.qty - done.get((label[:240], it.unit_price), 0)
        out.append({'it': it, 'label': label, 'left': max(left, 0)})
    return out


def _ratio(src):
    """Part réellement payée par article quand le ticket avait une réduction (fidélité, code promo)."""
    gross = sum((i.unit_price * i.qty for i in src.items.all()), Decimal('0'))
    return src.total / gross if gross else Decimal('1')


def make_code():
    return 'AV-' + ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(6))


def create(shop, src, picks, reason, kind, user, note='', client='', phone=''):
    """picks : {id de la ligne : (quantité, remettre en stock)}."""
    if kind not in dict(C.RETURN_KINDS):
        raise BnbError('Choisissez comment le client est remboursé.')
    if not (reason or '').strip():
        raise BnbError('Indiquez le motif du retour.')
    is_sale = isinstance(src, Sale)
    if is_sale and getattr(src, 'debt', None) is not None and src.debt.status == 'ouvert':
        raise BnbError('Ce ticket est vendu à crédit et pas encore payé : corrigez la dette dans Ventes à crédit.')
    when = src.created if is_sale else (src.delivered_at or src.created)
    days = (timezone.now() - when).days
    if days > shop.return_days and user.role not in ('proprietaire', 'gerant'):
        raise BnbError(f'Achat de plus de {shop.return_days} jours : seul le gérant ou le propriétaire accepte ce retour.')
    if not is_sale and kind == 'mobile':
        raise BnbError('Commande du Market payée par Mobile Money : le remboursement passe par une réclamation (remboursement pawaPay).')
    avail = {x['it'].id: x for x in items(src)}
    chosen = []
    for iid, (q, restock) in picks.items():
        x = avail.get(int(iid))
        q = to_int(q, 0)
        if not x or q <= 0:
            continue
        if q > x['left']:
            raise BnbError(f'{x["label"]} : {x["left"]} au plus peuvent être retournés.')
        chosen.append((x, q, restock))
    if not chosen:
        raise BnbError('Choisissez au moins un article et sa quantité.')
    ratio = min(_ratio(src), Decimal('1'))
    amount = r2(sum((x['it'].unit_price * q for x, q, _ in chosen), Decimal('0')) * ratio)
    phone = phone or (src.phone if is_sale else src.customer_phone)
    client = client or (src.client if is_sale else src.customer_name)
    with transaction.atomic():
        n = Return.objects.filter(shop=shop).count() + 1
        credit = None
        if kind in ('avoir', 'echange'):
            code = make_code()
            while StoreCredit.objects.filter(code=code).exists():
                code = make_code()
            credit = StoreCredit.objects.create(code=code, account=shop.account, shop=shop, client=client[:160], phone=(phone or '')[:40],
                                                amount=amount, balance=amount, expires=timezone.localdate() + timedelta(days=C.AVOIR_DAYS))
        ret = Return.objects.create(shop=shop, num=f'RET-{n:04d}', sale=src if is_sale else None, order=None if is_sale else src,
                                    client=client[:160], phone=(phone or '')[:40], reason=reason.strip()[:120], kind=kind, amount=amount,
                                    credit=credit, note=(note or '').strip()[:300], by=user.label if user else '')
        for x, q, restock in chosen:
            it = x['it']
            v = Variant.objects.filter(product_id=it.product_id, size=it.size, color=it.color).first() if it.product_id else None
            sn = split_serials(it.serials)[:q]
            ReturnLine.objects.create(ret=ret, variant=v, name=x['label'][:240], qty=q, unit_price=it.unit_price, restock=bool(restock and v),
                                      serials='\n'.join(sn))
            if restock and v:
                Variant.objects.filter(pk=v.pk).update(qty=F('qty') + q)
            if sn:  # appareil repris : sa garantie est close et son numéro peut être revendu
                Warranty.objects.filter(shop__account=shop.account, serial__in=sn).delete()
    audit(user, 'Retour ' + dict(C.RETURN_KINDS)[kind].lower(), shop.name, f'{ret.num} · {fmt_money(amount)} · {reason}')
    if credit and phone:
        notify.send(phone, f'BNB : {shop.name} vous remet un avoir de {fmt_money(amount)}, code {credit.code}, valable jusqu’au '
                           f'{credit.expires:%d/%m/%Y} dans les établissements de {shop.account.name}.', 'avoir', secret=credit.code)
    return ret


def credits_left(account):
    return StoreCredit.objects.filter(account=account, balance__gt=0, expires__gte=timezone.localdate()).aggregate(s=Sum('balance'))['s'] or 0
