"""Logique métier de BNB. Tout ce qui touche à l'argent, au stock et aux droits est calculé ici, côté serveur."""
import math
import time
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Q, Sum
from django.utils import timezone
from django.utils.translation import gettext as _

from . import constants as C
from . import geo, notify
from .models import (Account, Agent, AuditLog, LoyaltyEvent, LoyaltyMember, Order, OrderItem, Plan, PlatformConfig,
                     Product, Repair, Sale, SaleItem, Shop, TeamMember, Transfer, TransferLine, User, ValidationStep, Variant,
                     WalletEntry, Warranty, split_serials)
from .utils import digits, fmt_money, phone9, plural, r2


from .errors import BnbError  # noqa: E402,F401  (gardé ici : S.BnbError reste valable partout)


def now():
    return timezone.now()


def _hist(o, status):
    o.hist = (o.hist or []) + [{'s': status, 't': now().isoformat()}]


# ---------------------------------------------------------------- journal

def actor_label(user):
    if user is None:
        return 'Système'
    if user.kind == 'admin':
        return f'{user.label} · {dict(C.ADMIN_ROLES).get(user.role, "")}'
    return user.label


def audit(user, action, target='', detail=''):
    AuditLog.objects.create(role=user.role if user and user.kind == 'admin' else '', actor=actor_label(user),
                            action=action[:160], target=str(target)[:200], detail=str(detail)[:400])


# ---------------------------------------------------------------- portefeuille de l'établissement

def add_entry(shop, type_, label, amount, ref='', status='execute', created=None, counted=True):
    """Mouvement du portefeuille : ce que BNB doit à l'établissement. L'argent est sur le compte marchand pawaPay de BNB."""
    e = WalletEntry(shop=shop, type=type_, label=label[:200], amount=r2(amount), ref=ref[:80], status=status,
                    counted=counted, created=created or now())
    e.save()
    return e


def set_payout_number(shop, phone, operator, user=None):
    """Numéro Mobile Money qui reçoit les retraits. Un nouveau numéro n'est utilisable qu'après le délai de sécurité."""
    from . import pawapay
    msisdn = pawapay.msisdn(phone)
    if operator not in pawapay.PROVIDERS:
        raise BnbError('Choisissez l’opérateur du numéro de retrait.')
    if msisdn == shop.payout_phone and operator == shop.payout_op:
        return shop
    shop.payout_phone, shop.payout_op, shop.payout_since = msisdn, operator, now()
    shop.save(update_fields=['payout_phone', 'payout_op', 'payout_since'])
    if user is not None:
        audit(user, 'Numéro de retrait modifié', shop.name, f'{operator} · …{msisdn[-4:]}')
    from .payments import masked
    notify.event('payout_number', shop=shop, msg=f'{operator} {masked(msisdn)}')
    return shop


def payout_ready_at(shop):
    if not shop.payout_since:
        return None
    return shop.payout_since + timedelta(hours=cfg().payout_hold_hours)


def withdrawn_today(shop):
    since = now() - timedelta(hours=24)
    v = shop.wallet.filter(type='retrait', created__gte=since).exclude(status='echoue').aggregate(s=Sum('amount'))['s']
    return -(v or Decimal('0'))


WD_KEY = 'retrait-code:{shop}:{user}'


def withdraw_code(shop, user, amount):
    """Code à usage unique envoyé par SMS à la personne qui demande le retrait (valable 10 minutes, lié au montant)."""
    import secrets
    from django.core.cache import cache
    amount = r2(amount)
    _withdraw_checks(shop, amount)
    to = user.phone or (user.username if user.username.isdigit() else '') or shop.phone
    code = f'{secrets.randbelow(1000000):06d}'
    n = notify.send(to, f'BNB : code {code} pour retirer {fmt_money(amount)} de {shop.name}. Ne le donnez à personne, même à BNB.',
                    'code_retrait', secret=code)
    if not n or n.status != 'envoye':
        raise BnbError('Le code de retrait n’a pas pu être envoyé par SMS. Réessayez dans un instant.')
    cache.set(WD_KEY.format(shop=shop.pk, user=user.pk), {'code': code, 'amount': str(amount), 'tries': 0}, 600)
    return n


def _withdraw_checks(shop, amount):
    if amount <= 0:
        raise BnbError('Indiquez un montant.')
    if not shop.payout_phone:
        raise BnbError('Enregistrez d’abord le numéro Mobile Money qui reçoit les retraits.')
    ready = payout_ready_at(shop)
    if ready and ready > now():
        raise BnbError(f'Nouveau numéro de retrait : premier retrait possible le {timezone.localtime(ready):%d/%m à %H:%M} (sécurité).')
    cap = cfg().payout_daily_cap
    if cap and withdrawn_today(shop) + amount > cap:
        raise BnbError(f'Plafond de retrait atteint : {fmt_money(cap)} par 24 heures ({fmt_money(withdrawn_today(shop))} déjà retirés).')
    if amount > shop.balance():
        raise BnbError('Montant supérieur au solde disponible.')


def withdraw(shop, amount, code, user):
    """Retrait vers le numéro enregistré : versement pawaPay réel depuis le compte marchand de BNB."""
    import secrets
    from django.core.cache import cache
    from . import payments
    amount = r2(amount)
    key = WD_KEY.format(shop=shop.pk, user=user.pk)
    d = cache.get(key) or {}
    if not d or d.get('tries', 0) >= 5 or d.get('amount') != str(amount) or not secrets.compare_digest(str(d.get('code')), (code or '').strip()):
        if d:
            d['tries'] = d.get('tries', 0) + 1
            cache.set(key, d, 600)
        raise BnbError('Code de retrait incorrect ou expiré : demandez un nouveau code.')
    with transaction.atomic():
        Shop.objects.select_for_update().get(pk=shop.pk)
        _withdraw_checks(shop, amount)
        cache.delete(key)
        p = payments.payout(amount, shop.payout_phone, shop.payout_op, 'retrait', f'Retrait {shop.name}', shop=shop, by=user.label)
        e = add_entry(shop, 'retrait', f'Retrait vers {shop.payout_op} · {payments.masked(shop.payout_phone)}', -amount, ref=p.id, status='en_cours')
    audit(user, 'Retrait demandé', shop.name, f'{fmt_money(amount)} · {p.id}')
    notify.event('withdrawal', shop=shop, msg=p)
    return e


def recharge(shop, amount, operator, phone, user=None):
    """Rechargement du portefeuille : demande de paiement pawaPay sur le téléphone de la boutique."""
    from . import payments
    amount = r2(amount)
    if amount <= 0:
        raise BnbError('Indiquez un montant.')
    return payments.deposit(amount, phone or shop.phone, operator, 'recharge', f'Recharge BNB {shop.name}', shop=shop,
                            by=user.label if user else '')


# ---------------------------------------------------------------- forfaits

def max_shops(plan):
    return plan.max_shops or 0


def can_add_shop(account):
    mx = account.plan.max_shops
    return not mx or account.shops.exclude(status='refusee').count() < mx


def pay_plan(account, plan_key, shop, user=None):
    """Change ou renouvelle le forfait : payé depuis le portefeuille BNB de l'établissement affiché."""
    plan = Plan.objects.filter(key=plan_key).first()
    if not plan:
        raise BnbError('Forfait inconnu.')
    shops = list(account.shops.exclude(status='refusee'))
    if plan.max_shops and len(shops) > plan.max_shops:
        raise BnbError(f'Le forfait {plan.name} permet {plural(plan.max_shops, "établissement")} : le compte en a {len(shops)}.')
    for s in shops:
        if plan.max_products and s.products.count() > plan.max_products:
            raise BnbError(f'Trop d’articles à {s.name} pour le forfait {plan.name}.')
        if plan.max_users and s.team.count() > plan.max_users:
            raise BnbError(f'Trop d’utilisateurs à {s.name} pour le forfait {plan.name}.')
    with transaction.atomic():
        Shop.objects.select_for_update().get(pk=shop.pk)
        if shop.balance() < plan.price:
            raise BnbError(f'Solde insuffisant ({fmt_money(shop.balance())}) : rechargez {fmt_money(plan.price)} par Mobile Money.')
        start = max(now(), account.paid_until) if plan.key == account.plan_id else now()
        account.plan = plan
        account.paid_until = start + timedelta(days=30)
        account.save(update_fields=['plan', 'paid_until'])
        add_entry(shop, 'abonnement', f'Abonnement {plan.name} (30 jours)', -plan.price)
    return plan


# ---------------------------------------------------------------- commandes

def _order_num(k=None):
    base = ''
    n = int(time.time() * 1000)
    chars = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'
    while n:
        n, r = divmod(n, 36)
        base = chars[r] + base
    num = 'BNB-' + base[-5:] + (f'-{k}' if k else '')
    while Order.objects.filter(num=num).exists():
        num = num + 'X'
    return num


def place_orders(lines, customer, pay, operator='', promo_code=''):
    """Crée une commande par boutique. lines : [(variant_id, quantité)]. Prix (promotions comprises) et stock recalculés ici.
    promo_code : code promo d'une des boutiques du panier, appliqué à sa commande.
    Mobile Money : un seul paiement pawaPay pour tout le panier, validé par le client sur son téléphone ; les boutiques
    ne voient la commande comme « à préparer » qu'une fois le paiement reçu (payments._orders_paid)."""
    from . import delivery, pawapay, payments, promos
    name, phone = customer.get('name', '').strip(), customer.get('phone', '').strip()
    commune, addr = customer.get('commune', ''), customer.get('addr', '').strip()
    if not name or len(digits(phone)) < 9:
        raise BnbError(_('Indiquez votre nom et un numéro de téléphone valide.'))
    if commune not in C.COMMUNES:
        raise BnbError(_('Choisissez votre commune.'))
    if pay not in dict(C.PAY_CHOICES):
        raise BnbError(_('Choisissez un moyen de paiement.'))
    if pay != 'retrait' and not addr:
        raise BnbError(_('Indiquez l’adresse de livraison : un livreur LivBNB viendra à cette adresse.'))
    payer = ''
    if pay == 'mobile':
        if not pawapay.configured():
            raise BnbError(_('Le paiement Mobile Money n’est pas encore ouvert : choisissez le paiement à la livraison ou en boutique.'))
        if operator not in pawapay.PROVIDERS:
            raise BnbError(_('Choisissez votre opérateur Mobile Money.'))
        payer = pawapay.msisdn(customer.get('pay_phone') or phone)
    want = {}
    for vid, q in lines:
        q = int(q)
        if q > 0:
            want[int(vid)] = want.get(int(vid), 0) + q
    if not want:
        raise BnbError(_('Votre panier est vide.'))
    orders, code_used = [], False
    promo_code = (promo_code or '').strip()
    with transaction.atomic():
        vs = {v.id: v for v in Variant.objects.select_for_update().select_related('product__shop__account__plan').filter(id__in=want)}
        groups = {}
        for vid, q in want.items():
            v = vs.get(vid)
            if not v or not v.product.published or v.product.blocked:
                raise BnbError(_('Un article de votre panier n’est plus disponible.'))
            groups.setdefault(v.product.shop_id, []).append((v, q))
        for k, (sid, items) in enumerate(groups.items(), 1):
            shop = items[0][0].product.shop
            if not shop.visible():
                raise BnbError(_('{name} n’accepte plus de commandes pour le moment.').format(name=shop.name))
            if not shop.accepts(pay):
                raise BnbError(_('{name} n’accepte pas ce moyen de paiement.').format(name=shop.name))
            if pay != 'retrait' and not shop.delivers_to(commune):
                raise BnbError(_('{name} ne livre pas à {commune}.').format(commune=commune, name=shop.name))
            if pay != 'mobile' and shop.balance() < 0:
                raise BnbError(_('{name} accepte seulement Mobile Money pour le moment.').format(name=shop.name))
            o = Order(num=_order_num(k if len(groups) > 1 else None), shop=shop, customer_name=name[:160], customer_phone=phone[:40],
                      customer_commune=commune, customer_addr=addr[:240] if pay != 'retrait' else '', pay=pay,
                      operator=operator if pay == 'mobile' else '', rate=shop.account.plan.commission,
                      terms_version=str(customer.get('terms', ''))[:10], lang=str(customer.get('lang') or 'fr')[:5])
            pos = geo.valid_kin(customer.get('lat'), customer.get('lng')) if pay != 'retrait' and customer.get('lat') and customer.get('lng') else None
            if pos:
                o.dest_lat, o.dest_lng = pos
            _hist(o, 'nouvelle')
            total = Decimal('0')
            rows, auto = [], []
            for v, q in items:
                if q > v.qty:
                    raise BnbError(_('Stock insuffisant : {name} ({label}).').format(label=v.label, name=v.product.name))
                u, lp, plabel, pr = promos.line_price(v.product, v, q, 'market')
                total += u * q
                rows.append((v, q, u, lp, plabel))
                if pr:
                    auto.append((pr, (lp - u) * q))
            pcode, pdisc = None, Decimal('0')
            if promo_code and not code_used:
                from .models import Promo
                if Promo.objects.filter(shop=shop, code__iexact=promo_code).exists():
                    try:
                        pcode, pdisc = promos.code_discount(shop, promo_code, [(v.product, u * q) for v, q, u, *_ in rows], 'market')
                    except promos.PromoError as e:
                        raise BnbError(str(e))
                    code_used = True
            o.discount, o.promo_code = r2(pdisc), pcode.code if pcode else ''
            o.total = r2(total - pdisc)
            if pay != 'retrait':  # frais de livraison selon la distance par la route, payés par le client
                bulky = any(v.product.bulky for v, _q in items)
                o.delivery_fee, o.delivery_km = delivery.fee(shop, commune, customer.get('lat'), customer.get('lng'), bulky)
            if pay == 'mobile':
                o.pay_state = 'attente'
                o.log('En attente du paiement Mobile Money du client')
            o.save()
            for v, q, u, lp, plabel in rows:
                OrderItem.objects.create(order=o, product=v.product, name=v.product.name, size=v.size, color=v.color, qty=q, unit_price=u,
                                         list_price=lp, promo=plabel[:80])
                Variant.objects.filter(pk=v.pk).update(qty=F('qty') - q)
            for pr, given in auto:
                promos.record(pr, given)
            if pcode:
                promos.record(pcode, pdisc)
            orders.append(o)
        if promo_code and not code_used:
            raise BnbError(_('Code promo « {upper} » inconnu pour les boutiques de ce panier.').format(upper=promo_code.upper()))
    if pay == 'mobile':
        total_all = sum((o.amount_due for o in orders), Decimal('0'))
        label = f'BNB {orders[0].num.replace("BNB-", "")}' if len(orders) == 1 else f'BNB {len(orders)} commandes'
        p = payments.deposit(total_all, payer, operator, 'commande', label, orders=orders, by=name)
        for o in orders:
            o.payment, o.pay_state = p, 'attente'
        return orders
    for o in orders:
        notify.event('order_new', order=o)
    return orders


def cancel_unpaid(o, why):
    """Paiement Mobile Money refusé ou échoué : la commande est annulée et le stock revient en boutique."""
    with transaction.atomic():
        o = Order.objects.select_for_update().get(pk=o.pk)
        if o.status != 'nouvelle' or o.paid:
            return o
        for it in o.items.all():
            if it.product_id:
                v = Variant.objects.filter(product_id=it.product_id, size=it.size, color=it.color).first()
                if v:
                    Variant.objects.filter(pk=v.pk).update(qty=F('qty') + it.qty)
        o.status, o.pay_state = 'annulee', 'echec'
        _hist(o, 'annulee')
        o.log(f'Paiement Mobile Money non abouti : {why}')
        if o.liv in ('proposee', 'acceptee', 'aucun'):
            o.liv, o.agent = '', None
        o.save()
    return o


def busy_agent_ids(exclude_order=None):
    q = Order.objects.filter(liv__in=C.ACTIVE_LIV).exclude(status='annulee').exclude(agent=None)
    if exclude_order:
        q = q.exclude(pk=exclude_order.pk)
    return set(q.values_list('agent_id', flat=True))


def dispatch(o, skip=()):
    """Propose la mission au livreur en ligne le plus proche du client (livreurs BNB ou de la boutique)."""
    busy = busy_agent_ids(o)
    tried = set(o.tried or []) | set(skip)
    cands = Agent.objects.filter(status='actif', online=True).filter(Q(owner='bnb') | Q(account_id=o.shop.account_id))
    if o.bulky:
        cands = cands.filter(vehicle='voiture')  # frigo, machine à laver, groupe… : livreur en voiture uniquement
    d = geo.dest_ll(o)
    best, best_km = None, None
    from . import delivery
    cod = o.pay == 'livraison'
    for a in cands:
        if a.id in busy or a.id in tried:
            continue
        if cod and not delivery.can_take_cash(a):
            continue  # trop d'espèces non remises : pas de commande payée en espèces
        km = geo.road_km(geo.agent_pos(a), d)
        if best is None or km < best_km:
            best, best_km = a, km
    if best:
        o.liv, o.agent, o.offered_at = 'proposee', best, now()
        o.tried = list(tried | {best.id})
        o.log(f'Proposée à {best.name} (' + f'{best_km:.1f}'.replace('.', ',') + ' km du client)')
    else:
        o.liv, o.agent, o.offered_at = 'aucun', None, None
        o.tried = list(tried)
        o.log('Aucun livreur en voiture disponible (article encombrant)' if o.bulky else 'Aucun livreur disponible')
    o.save()
    if o.liv == 'proposee' and o.agent and not o.agent.gps_on():
        notify.event('mission', order=o)  # livreur sans l'application : mission envoyée aussi par SMS
    return o


def expire_offers():
    """Une mission sans réponse au bout de 3 minutes passe au livreur suivant."""
    lim = now() - timedelta(seconds=C.OFFER_SECONDS)
    for o in Order.objects.filter(liv='proposee', offered_at__lt=lim).exclude(status='annulee').select_related('shop')[:10]:
        dispatch(o)


NEXT = {'nouvelle': ('confirmee', 'annulee'), 'confirmee': ('expediee', 'annulee'), 'expediee': ('livree',)}


def order_step(o, new, user=None, by_system=False):
    """Fait avancer une commande. La livraison LivBNB pilote elle-même l'expédition et la remise."""
    if new not in NEXT.get(o.status, ()):
        raise BnbError('Cette étape n’est plus possible pour cette commande.')
    if new == 'confirmee' and o.awaiting_payment:
        raise BnbError('Le client n’a pas encore validé le paiement Mobile Money : attendez sa confirmation.')
    live = o.liv not in ('', 'aucun')
    if not by_system and live and new in ('expediee', 'livree'):
        raise BnbError('Cette commande est suivie par LivBNB : le livreur la fait avancer.')
    if new == 'annulee' and o.liv in ('enroute', 'recue', 'validee'):
        raise BnbError('Le livreur a déjà le colis : la commande ne peut plus être annulée.')
    with transaction.atomic():
        o = Order.objects.select_for_update().get(pk=o.pk)
        if new not in NEXT.get(o.status, ()):
            raise BnbError('Cette étape n’est plus possible pour cette commande.')
        o.status = new
        _hist(o, new)
        if new == 'livree':
            _settle(o)
        if new == 'annulee':
            for it in o.items.all():
                if it.product_id:
                    v = Variant.objects.filter(product_id=it.product_id, size=it.size, color=it.color).first()
                    if v:
                        Variant.objects.filter(pk=v.pk).update(qty=F('qty') + it.qty)
            if o.paid:
                from . import payments
                payments.refund_order(o, 'Commande annulée', by=user.label if user else 'BNB')
                o.log(f'Remboursement de {fmt_money(o.amount_due)} demandé à pawaPay')
            if o.liv in ('proposee', 'acceptee', 'aucun'):
                o.liv, o.agent = '', None
        o.save()
    if new == 'confirmee' and o.needs_delivery and o.liv in ('', 'aucun'):
        dispatch(o)
    notify.event({'confirmee': 'order_confirmed', 'annulee': 'order_cancelled', 'livree': 'delivered'}.get(new, ''), order=o)
    if user is not None:
        audit(user, 'Commande ' + dict(C.ORDER_STATUS)[new].lower(), o.num, o.shop.name) if user.kind == 'admin' else None
    return o


def _settle(o):
    """Livraison confirmée : la part de la boutique est créditée sur son portefeuille BNB (l'argent est sur le compte
    marchand pawaPay de BNB, retirable vers Mobile Money) ; commission de BNB ; points de fidélité ; garanties."""
    o.commission = r2(o.total * o.rate / 100)
    o.delivered_at = now()
    for it in o.items.select_related('product'):
        _open_warranties(o.shop, it, it.serial_list, o.customer_name, o.customer_phone, order=o)
    if o.paid:
        add_entry(o.shop, 'reversement', f'Crédité après livraison · {o.num}', o.total - o.commission, ref=o.id)
        from .commerce import withhold_recovery
        withhold_recovery(o.shop, o.total - o.commission, o.num)
    else:
        add_entry(o.shop, 'commission', f'Commission {o.rate.normalize()} % · {o.num}', -o.commission, ref=o.id)
    acct = o.shop.account
    if acct.loyalty_on() and acct.ly_market:
        sub = sum((it.unit_price * it.qty for it in o.items.all()), Decimal('0'))
        pts = int(math.floor(sub * acct.ly_per))
        if pts and len(digits(o.customer_phone)) >= 9:
            ly_apply(acct, o.customer_phone, o.customer_name, gain=pts, ref='Commande ' + o.num, shop=o.shop)
            o.loyalty_points = pts
    from . import fiscal
    fiscal.issue(o.shop, order=o)


# ---------------------------------------------------------------- LivBNB

def agent_mission(agent):
    return (Order.objects.filter(agent=agent, liv__in=C.ACTIVE_LIV).exclude(status='annulee')
            .select_related('shop').order_by('-offered_at').first())


def agent_accept(agent, o):
    if o.liv != 'proposee' or o.agent_id != agent.id:
        raise BnbError('Cette mission n’est plus disponible.')
    p = geo.agent_pos(agent)
    o.liv, o.accepted_at, o.from_lat, o.from_lng = 'acceptee', now(), p['lat'], p['lng']
    o.log(f'Acceptée par {agent.name}')
    o.save()


def agent_refuse(agent, o):
    if o.liv != 'proposee' or o.agent_id != agent.id:
        raise BnbError('Cette mission n’est plus disponible.')
    o.log(f'Refusée par {agent.name}')
    dispatch(o, skip=[agent.id])


def agent_take(agent, o):
    if o.liv != 'acceptee' or o.agent_id != agent.id:
        raise BnbError('Cette mission n’est plus disponible.')
    if o.status == 'nouvelle':
        raise BnbError('La boutique n’a pas encore confirmé la commande.')
    o.liv, o.taken_at = 'enroute', now()
    if o.status == 'confirmee':
        o.status = 'expediee'
        _hist(o, 'expediee')
    o.log(f'{agent.name} a pris le colis')
    o.save()
    notify.event('liv_enroute', order=o)
    from . import delivery
    delivery.send_handover_code(o)  # le client donnera ce code au livreur à la remise


def client_confirm(o):
    if o.liv != 'enroute':
        raise BnbError(_('Le livreur n’a pas encore pris votre colis.'))
    o.liv, o.rcv_at = 'recue', now()
    o.log('Réception confirmée par le client')
    o.save()


def agent_validate(agent, o, cash_ok=False, code='', lat=None, lng=None, acc=None, photo=None):
    """Remise du colis : code donné par le client (reçu par SMS), position GPS du livreur et photo facultative."""
    from . import delivery
    if o.liv not in ('enroute', 'recue') or o.agent_id != agent.id:
        raise BnbError(_('Cette mission n’est pas en cours de livraison.'))
    if o.pay == 'livraison' and not cash_ok:
        raise BnbError(_('Confirmez que vous avez encaissé {amount_due_} en espèces.').format(amount_due_=fmt_money(o.amount_due)))
    delivery.check_handover_code(o, code)
    delivery.save_proof(o, lat, lng, acc, photo)
    o.liv, o.validated_at = 'validee', now()
    if o.rcv_at is None:
        o.rcv_at = o.validated_at
    far = f', à {o.pod_dist} m de l’adresse' if o.pod_dist is not None else ', sans position GPS'
    o.log(f'Remise validée par {agent.name} avec le code du client{far}')
    o.save()
    if o.status != 'livree':
        if o.status == 'confirmee':
            o.status = 'expediee'
            o.save(update_fields=['status'])
        order_step(o, 'livree', by_system=True)
    delivery.settle(o)


def agent_set_online(agent, on):
    if not on and agent_mission(agent):
        raise BnbError('Terminez votre mission avant de passer hors ligne.')
    agent.online = bool(on)
    agent.save(update_fields=['online'])


def agent_position(agent, lat, lng, acc=None):
    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
        raise BnbError('Position invalide.')
    agent.lat, agent.lng, agent.gps_at = round(lat, 6), round(lng, 6), now()
    agent.acc = int(min(acc, 99999)) if acc and acc > 0 else None
    agent.save(update_fields=['lat', 'lng', 'gps_at', 'acc'])


# ---------------------------------------------------------------- fidélité

def ly_redeem(acct, points, total):
    n = max(0, min(int(points // acct.ly_block), int(Decimal(total) // acct.ly_val))) if acct.ly_block and acct.ly_val else 0
    return n * acct.ly_block, r2(n * acct.ly_val)


def ly_member(acct, phone):
    p9 = phone9(phone)
    if len(p9) < 9:
        return None
    return LoyaltyMember.objects.filter(account=acct, phone9=p9).first()


def ly_apply(acct, phone, name='', gain=0, use=0, adj=0, ref='', note='', shop=None):
    p9 = phone9(phone)
    if len(p9) < 9:
        return None
    with transaction.atomic():
        m, _ = LoyaltyMember.objects.select_for_update().get_or_create(account=acct, phone9=p9, defaults={'phone': phone.strip()[:40]})
        if name and name.strip():
            m.name = name.strip()[:60]
        if use > m.points:
            raise BnbError('Points insuffisants.')
        m.points = max(0, m.points + gain - use + adj)
        m.earned += gain
        m.spent += use
        if gain or use:
            m.visits += 1
        m.last_at = now()
        m.save()
        LoyaltyEvent.objects.create(member=m, gain=gain, used=use, adj=adj, ref=ref[:80], note=note[:120], shop=shop)
    return m


# ---------------------------------------------------------------- caisse

def pos_sale(shop, lines, pay, client='', phone='', use_points=False, user=None, serials=None, promo_code='', avoir_code='',
             offline_uid=None, offline_at=None):
    """Vente en caisse. Prix (promotions comprises), stock, fidélité, code promo et avoir sont calculés ici.
    offline_uid : vente faite hors connexion et envoyée plus tard (le stock peut alors passer sous zéro)."""
    from . import fiscal, promos
    from .models import StoreCredit
    serials = serials or {}
    if pay not in dict(C.POS_PAY_ALL) or pay == 'avoir':
        raise BnbError('Choisissez le moyen de paiement.')
    if pay == 'credit' and not shop.credit_active():
        raise BnbError('La vente à crédit n’est pas activée pour cet établissement.')
    want = {}
    for vid, q in lines:
        q = int(q)
        if q > 0:
            want[int(vid)] = want.get(int(vid), 0) + q
    if not want:
        raise BnbError('Le ticket est vide.')
    if offline_uid and Sale.objects.filter(offline_uid=offline_uid).exists():
        return Sale.objects.get(offline_uid=offline_uid)  # déjà reçue : renvoyer la même vente
    acct = shop.account
    with transaction.atomic():
        vs = {v.id: v for v in Variant.objects.select_for_update().select_related('product__shop').filter(id__in=want, product__shop=shop)}
        rows, gross, auto = [], Decimal('0'), []
        for vid, q in want.items():
            v = vs.get(vid)
            if not v:
                raise BnbError('Article introuvable dans cet établissement.')
            if q > v.qty and not offline_uid:
                raise BnbError(f'Stock insuffisant : {v.product.name} ({v.label}).')
            u, lp, plabel, pr = promos.line_price(v.product, v, q, 'caisse')
            sn = split_serials(serials.get(vid, ''))
            if v.product.serial_tracked:
                check_serials(shop, v.product, sn, q)
            rows.append((v, q, u, sn[:q], lp, plabel))
            gross += u * q
            if pr:
                auto.append((pr, (lp - u) * q))
        gross = r2(gross)
        keep_phone = len(phone9(phone)) >= 9
        ly = acct.loyalty_on() and keep_phone
        used, disc = 0, Decimal('0')
        if ly and use_points:
            m = ly_member(acct, phone)
            if m:
                used, disc = ly_redeem(acct, m.points, gross)
        try:
            pcode, pdisc = promos.code_discount(shop, promo_code, [(v.product, u * q) for v, q, u, *_ in rows], 'caisse')
        except promos.PromoError as e:
            raise BnbError(str(e))
        pdisc = min(pdisc, gross - disc)
        total = r2(gross - disc - pdisc)
        credit_used, avoir = Decimal('0'), None
        if avoir_code.strip():
            if pay == 'credit':
                raise BnbError('Un avoir ne se combine pas avec une vente à crédit.')
            avoir = StoreCredit.objects.select_for_update().filter(code__iexact=avoir_code.strip(), account=acct).first()
            if not avoir or not avoir.usable:
                raise BnbError(f'Avoir « {avoir_code.strip().upper()} » inconnu, épuisé ou expiré.')
            credit_used = min(avoir.balance, total)
            avoir.balance -= credit_used
            avoir.save(update_fields=['balance'])
        gain = int(math.floor(total * acct.ly_per)) if ly else 0
        when = offline_at or now()
        sale = Sale.objects.create(shop=shop, pay='avoir' if avoir and credit_used == total else pay, total=total, gross=gross, discount=disc,
                                   client=client.strip()[:160], phone=phone.strip()[:40] if (ly or pay == 'credit' or avoir) else '',
                                   ly_gain=gain, ly_used=used, seller=user, created=when, promo_code=pcode.code if pcode else '',
                                   promo_discount=pdisc, avoir_code=avoir.code if avoir else '', avoir_amount=credit_used, offline_uid=offline_uid)
        for v, q, u, sn, lp, plabel in rows:
            it = SaleItem.objects.create(sale=sale, product=v.product, name=v.product.name, size=v.size, color=v.color, qty=q, unit_price=u,
                                         serials='\n'.join(sn), list_price=lp, promo=plabel[:80])
            Variant.objects.filter(pk=v.pk).update(qty=F('qty') - q)
            _open_warranties(shop, it, sn, client, phone, sale=sale)
        if ly:
            ly_apply(acct, phone, client, gain=gain, use=used, ref='Ticket ' + sale.id[-6:].upper(), shop=shop)
        for pr, given in auto:
            promos.record(pr, given)
        if pcode:
            promos.record(pcode, pdisc)
        fiscal.issue(shop, sale=sale)
    return sale


# ---------------------------------------------------------------- garanties et SAV (électroménager, électronique)

def serial_owner(acct, serial, exclude=None):
    """Garantie déjà ouverte sur ce numéro dans le compte (un appareil ne se vend qu'une fois)."""
    qs = Warranty.objects.filter(shop__account=acct, serial__iexact=serial)
    if exclude is not None:
        qs = qs.exclude(pk=exclude.pk)
    return qs.select_related('shop').first()


def check_serials(shop, product, sn, qty):
    if len(sn) < qty:
        raise BnbError(f'Saisissez le numéro de série (IMEI) de chaque appareil : {product.name}, {plural(qty, "numéro")} attendu{"s" if qty > 1 else ""}.')
    if len(sn) > qty:
        raise BnbError(f'{product.name} : {len(sn)} numéros saisis pour {plural(qty, "appareil")}.')
    for x in sn:
        w = serial_owner(shop.account, x)
        if w:
            raise BnbError(f'Le numéro {x} est déjà vendu ({w.name}, {w.source.lower()}, {w.shop.name}). Vérifiez l’appareil.')


def _open_warranties(shop, item, sn, client, phone, sale=None, order=None):
    p = item.product
    if not p or not p.warranty_months:
        return
    variant = ' · '.join(x for x in (item.size, item.color) if x and x not in ('Unique', '—'))
    for i in range(item.qty):
        Warranty.objects.create(shop=shop, product=p, name=p.name, variant=variant[:110], serial=sn[i] if i < len(sn) else '',
                                client=(client or '').strip()[:160], phone=(phone or '').strip()[:40], sale=sale, order=order,
                                months=p.warranty_months, start=timezone.localdate())


def order_serials(o, data):
    """La boutique note les numéros de série des appareils avant la remise au client ou au livreur."""
    if o.status in ('livree', 'annulee'):
        raise BnbError('Commande close : complétez les numéros dans Garanties et SAV.')
    acct = o.shop.account
    seen = []
    with transaction.atomic():
        for it in o.items.select_related('product'):
            if not (it.product and (it.product.serial_tracked or it.product.warranty_months)):
                continue
            sn = split_serials(data.get(f'sn_{it.pk}', ''))
            if len(sn) > it.qty:
                raise BnbError(f'{it.name} : {len(sn)} numéros saisis pour {plural(it.qty, "appareil")}.')
            for x in sn:
                w = serial_owner(acct, x)
                if w or x in seen:
                    raise BnbError(f'Le numéro {x} est déjà utilisé' + (f' ({w.name}, {w.source.lower()}).' if w else ' dans cette commande.'))
                seen.append(x)
            it.serials = '\n'.join(sn)
            it.save(update_fields=['serials'])
    return o


def missing_serials(o):
    """Appareils suivis par numéro de série dont le numéro n'est pas encore noté."""
    return sum(max(0, it.qty - len(it.serial_list)) for it in o.items.all() if it.product and it.product.serial_tracked)


def warranty_set_serial(w, serial, user=None):
    sn = split_serials(serial)
    if len(sn) != 1:
        raise BnbError('Saisissez un seul numéro de série ou IMEI.')
    other = serial_owner(w.shop.account, sn[0], exclude=w)
    if other:
        raise BnbError(f'Le numéro {sn[0]} est déjà enregistré ({other.name}, {other.source.lower()}).')
    w.serial = sn[0]
    w.save(update_fields=['serial'])
    return w


def find_warranties(acct, q):
    q = (q or '').strip()
    qs = Warranty.objects.filter(shop__account=acct).select_related('shop', 'order', 'sale')
    if not q:
        return qs
    d = digits(q)
    cond = Q(serial__icontains=q.upper()) | Q(client__icontains=q) | Q(name__icontains=q)
    if len(d) >= 6:
        # téléphones saisis avec ou sans espaces ni indicatif : comparaison sur les chiffres
        tail = phone9(d)[-6:]
        cond |= Q(id__in=[w.id for w in Warranty.objects.filter(shop__account=acct).only('id', 'phone') if tail in digits(w.phone)])
    return qs.filter(cond)


def _repair_num():
    last = Repair.objects.order_by('-num').values_list('num', flat=True).first()
    n = int(last.split('-')[1]) + 1 if last and '-' in last and last.split('-')[1].isdigit() else 1001
    return f'SAV-{n}'


def _rlog(r, status, user, note=''):
    r.hist = (r.hist or []) + [{'s': status, 't': now().isoformat(), 'by': actor_label(user), 'n': note[:300]}]


def repair_open(shop, data, user=None, warranty=None):
    """Le client dépose son appareil : sous garantie (retrouvée par numéro ou téléphone) ou hors garantie avec devis."""
    problem = (data.get('problem') or '').strip()
    if len(problem) < 4:
        raise BnbError('Décrivez la panne indiquée par le client.')
    if warranty is not None:
        if warranty.shop.account_id != shop.account_id:
            raise BnbError('Garantie introuvable.')
        name, serial = warranty.name + (f' ({warranty.variant})' if warranty.variant else ''), warranty.serial
        client = (data.get('client') or warranty.client or '').strip()
        phone = (data.get('phone') or warranty.phone or '').strip()
        under = warranty.is_active
    else:
        name = (data.get('name') or '').strip()
        sn = split_serials(data.get('serial', ''))
        serial = sn[0] if sn else ''
        client, phone = (data.get('client') or '').strip(), (data.get('phone') or '').strip()
        under = False
        if not name:
            raise BnbError('Indiquez l’appareil déposé.')
    if not client or len(digits(phone)) < 9:
        raise BnbError('Indiquez le nom et le téléphone du client.')
    from .utils import dec
    quote = Decimal('0') if under else max(Decimal('0'), dec(data.get('quote'), Decimal('0')))
    with transaction.atomic():
        r = Repair(num=_repair_num(), shop=shop, warranty=warranty, name=name[:200], serial=serial, client=client[:160], phone=phone[:40],
                   problem=problem[:2000], under_warranty=under, quote=quote)
        _rlog(r, 'recu', user, 'Sous garantie' if under else (f'Hors garantie · devis {fmt_money(quote)}' if quote else 'Hors garantie'))
        r.save()
    return r


def repair_step(r, new, note='', user=None, new_serial=''):
    if new not in C.SAV_NEXT.get(r.status, ()):
        raise BnbError('Cette étape n’est plus possible pour cette prise en charge.')
    note = (note or '').strip()
    sn = split_serials(new_serial)
    if new == 'refuse' and len(note) < 3:
        raise BnbError('Indiquez dans la note pourquoi la prise en charge est refusée.')
    if new == 'echange':
        if len(sn) != 1:
            raise BnbError('Indiquez le numéro de série (IMEI) de l’appareil neuf remis au client.')
        other = serial_owner(r.shop.account, sn[0], exclude=r.warranty)
        if other:
            raise BnbError(f'Le numéro {sn[0]} est déjà vendu ({other.name}, {other.source.lower()}).')
    with transaction.atomic():
        r = Repair.objects.select_for_update().get(pk=r.pk)
        if new not in C.SAV_NEXT.get(r.status, ()):
            raise BnbError('Cette étape n’est plus possible pour cette prise en charge.')
        if new == 'echange':
            note = (f'Appareil neuf n° {sn[0]}. ' + note).strip()
            if r.warranty_id:
                # l'appareil remis au client reprend la garantie restante sous son propre numéro
                Warranty.objects.filter(pk=r.warranty_id).update(serial=sn[0])
        r.status, r.note, r.updated = new, note[:300], now()
        _rlog(r, new, user, r.note)
        r.save()
    if new == 'pret':
        notify.event('repair_ready', msg=r)
    return r


# ---------------------------------------------------------------- transferts de stock

def transfer_send(src, dst, lines, note='', user=None):
    if not dst or dst.pk == src.pk or dst.account_id != src.account_id or dst.status == 'refusee':
        raise BnbError('Choisissez l’établissement qui reçoit.')
    want = {}
    for vid, q in lines:
        q = int(q)
        if q > 0:
            want[int(vid)] = want.get(int(vid), 0) + q
    if not want:
        raise BnbError('Ajoutez au moins un article.')
    with transaction.atomic():
        vs = {v.id: v for v in Variant.objects.select_for_update().select_related('product').filter(id__in=want, product__shop=src)}
        n = Transfer.objects.filter(account=src.account).count() + 1
        t = Transfer.objects.create(account=src.account, from_shop=src, to_shop=dst, num=f'TR-{n:04d}', note=note.strip()[:300],
                                    sent_by=user.label if user else '')
        for vid, q in want.items():
            v = vs.get(vid)
            if not v:
                raise BnbError('Article introuvable dans cet établissement.')
            if q > v.qty:
                raise BnbError(f'Stock insuffisant pour {v.product.name} ({v.label}) : {v.qty} disponible(s).')
            p = v.product
            TransferLine.objects.create(transfer=t, product=p, name=p.name, ref=p.ref, kind=p.kind, size=v.size, color=v.color,
                                        price=v.price, cost=v.cost, qty=q)
            Variant.objects.filter(pk=v.pk).update(qty=F('qty') - q)
    return t


def transfer_cancel(t, user=None):
    with transaction.atomic():
        t = Transfer.objects.select_for_update().get(pk=t.pk)
        if t.status != 'envoye':
            raise BnbError('Ce transfert n’est plus en route.')
        for line in t.lines.all():
            v = Variant.objects.filter(product_id=line.product_id, size=line.size, color=line.color).first() if line.product_id else None
            if v:
                Variant.objects.filter(pk=v.pk).update(qty=F('qty') + line.qty)
        t.status, t.closed_at = 'annule', now()
        t.save()
    return t


def transfer_receive(t, received, user=None):
    """received : {id de ligne: quantité reçue}. Un article absent de la destination y est créé."""
    with transaction.atomic():
        t = Transfer.objects.select_for_update().get(pk=t.pk)
        if t.status != 'envoye':
            raise BnbError('Ce transfert n’est plus en route.')
        dst = t.to_shop
        made = 0
        for line in t.lines.select_related('product'):
            qr = received.get(line.id, line.qty)
            qr = max(0, min(line.qty, int(qr)))
            line.qty_received = qr
            if qr:
                cand = Product.objects.filter(shop=dst)
                p = (cand.filter(ref=line.ref).first() if line.ref else None) or cand.filter(name__iexact=line.name, kind=line.kind).first()
                if not p:
                    src = line.product
                    p = Product.objects.create(shop=dst, name=line.name, ref=line.ref, kind=line.kind or (src.kind if src else ''),
                                               cat=src.cat if src else '', color=src.color if src else '#8a8f98', wax=src.wax if src else False,
                                               price=(src.price if src else (line.price or 0)), unit=src.unit if src else '',
                                               desc=src.desc if src else '', published=not dst.is_depot,
                                               gros_min=src.gros_min if src else None, gros_price=src.gros_price if src else None,
                                               gros_pct=src.gros_pct if src else None, min_stock=src.min_stock if src else 1,
                                               **({f: getattr(src, f) for f in ('brand', 'model', 'condition', 'warranty_months', 'serial_tracked', 'bulky', 'specs')} if src else {}))
                    if src:
                        for ph in src.photos.all():
                            p.photos.create(image=ph.image.name, position=ph.position)
                    made += 1
                v = p.variants.filter(size=line.size, color=line.color).first()
                if v:
                    Variant.objects.filter(pk=v.pk).update(qty=F('qty') + qr)
                else:
                    p.variants.create(size=line.size, color=line.color, qty=qr, price=line.price, cost=line.cost, position=p.variants.count())
                line.to_product = p
            line.save()
        t.status, t.received_at, t.received_by = 'recu', now(), user.label if user else ''
        t.save()
    return t, made


# ---------------------------------------------------------------- validation des boutiques (3 étapes)

def step_checks(shop, step):
    items = []
    if step == 'mod':
        items += [(k, n, bool((shop.kyc or {}).get(k)), 'kyc') for k, n in C.KYC]
    items += [(k, n, bool((shop.vchk or {}).get(k)), 'vchk') for k, n in C.VCHK.get(step, [])]
    return items


def step_ready(shop, step):
    return all(c[2] for c in step_checks(shop, step))


def toggle_check(shop, user, kind, key, on):
    step = shop.current_step()
    if shop.status != 'attente' or not step or C.STEP_ROLE[step] != user.role:
        raise BnbError('Ce contrôle appartient à une autre étape.')
    if kind == 'kyc':
        if step != 'mod' or key not in dict(C.KYC):
            raise BnbError('Les documents sont vérifiés par la modération.')
        if key in C.KYC_DOCS:  # contrôle lié à un document joint : il faut l'avoir reçu
            from . import documents
            documents.mark_kind(shop, user, key, on)
            shop.refresh_from_db(fields=['kyc'])
            shop.kyc = dict(shop.kyc or {}, **{key: bool(on)})
            shop.save(update_fields=['kyc'])
            return
        shop.kyc = dict(shop.kyc or {}, **{key: bool(on)})
    else:
        if key not in dict(C.VCHK[step]):
            raise BnbError('Ce contrôle appartient à une autre étape.')
        shop.vchk = dict(shop.vchk or {}, **{key: bool(on)})
    shop.save(update_fields=['kyc', 'vchk'])


def sign_step(shop, user, note=''):
    with transaction.atomic():
        shop = Shop.objects.select_for_update().get(pk=shop.pk)
        step = shop.current_step()
        if shop.status != 'attente' or not step:
            raise BnbError('Cette boutique n’attend plus de validation.')
        if C.STEP_ROLE[step] != user.role:
            raise BnbError(f'Étape réservée au rôle {dict(C.ADMIN_ROLES)[C.STEP_ROLE[step]]}.')
        if not step_ready(shop, step):
            raise BnbError('Cochez tous les points de contrôle avant de valider.')
        if shop.validations.filter(ok=True, user=user).exists():
            raise BnbError('Vous avez déjà validé une autre étape : une autre personne doit valider celle-ci.')
        ValidationStep.objects.create(shop=shop, step=step, ok=True, user=user, by_name=user.label, role=user.role, note=note.strip()[:300])
        if step == 'adm':
            acct = shop.account
            first = not acct.shops.exclude(pk=shop.pk).filter(status__in=('active', 'suspendue')).exists()
            shop.status, shop.reject_reason, shop.reject_step = 'active', '', ''
            shop.save(update_fields=['status', 'reject_reason', 'reject_step'])
            if first:
                acct.paid_until = now() + timedelta(days=30)
                acct.save(update_fields=['paid_until'])
            v = {x.step: x for x in shop.validations.all()}
            audit(user, 'Boutique activée · 3 validations', shop.name, f'Modération : {v["mod"].by_name} · Finance : {v["fin"].by_name}' + (f' · {note}' if note else ''))
            notify.event('shop_active', shop=shop)
        else:
            audit(user, 'Validation · ' + C.STEP_NAME[step], shop.name, note or 'Contrôles conformes')
    return step


def refuse_step(shop, user, reason, note=''):
    with transaction.atomic():
        shop = Shop.objects.select_for_update().get(pk=shop.pk)
        step = shop.current_step()
        if shop.status != 'attente' or not step:
            raise BnbError('Cette boutique n’attend plus de validation.')
        if C.STEP_ROLE[step] != user.role:
            raise BnbError(f'Étape réservée au rôle {dict(C.ADMIN_ROLES)[C.STEP_ROLE[step]]}.')
        reason = reason if reason in C.REJECT_REASONS else C.REJECT_REASONS[0]
        ValidationStep.objects.create(shop=shop, step=step, ok=False, user=user, by_name=user.label, role=user.role, note=note.strip()[:300], reason=reason)
        shop.status, shop.reject_reason, shop.reject_step = 'refusee', reason, step
        shop.save(update_fields=['status', 'reject_reason', 'reject_step'])
        audit(user, 'Inscription refusée · ' + C.STEP_NAME[step], shop.name, reason + (f' · {note}' if note else ''))
    return step


def reexamine(shop, user):
    if shop.status != 'refusee':
        raise BnbError('Seule une inscription refusée peut être réexaminée.')
    if user.role not in ('super', 'moderation'):
        raise BnbError('Réservé au super-admin et à la modération.')
    shop.validations.all().delete()
    shop.status, shop.reject_reason, shop.reject_step = 'attente', '', ''
    shop.save(update_fields=['status', 'reject_reason', 'reject_step'])
    audit(user, 'Inscription réexaminée', shop.name)


def set_shop_status(shop, user, status):
    if status == 'active' and shop.status != 'suspendue':
        raise BnbError('Une nouvelle boutique s’active par les trois validations.')
    if status not in ('active', 'suspendue'):
        raise BnbError('Statut inconnu.')
    shop.status = status
    shop.save(update_fields=['status'])
    audit(user, 'Boutique réactivée' if status == 'active' else 'Boutique suspendue', shop.name)


# ---------------------------------------------------------------- inscription et établissements

def register(data, password, files=()):
    """« Créer ma boutique » : compte, premier établissement, propriétaire. Statut : en attente de validation.
    files : documents déjà vérifiés par documents.read_upload, [(genre, octets, extension, nom)], chiffrés après la création."""
    from .utils import login_key
    name = data.get('name', '').strip()
    owner = data.get('owner', '').strip()
    phone = data.get('phone', '').strip()
    if len(name) < 2:
        raise BnbError('Indiquez le nom de votre boutique.')
    if not owner:
        raise BnbError('Indiquez le nom du responsable.')
    if len(digits(phone)) < 9:
        raise BnbError('Indiquez un téléphone valide.')
    if len(password or '') < 8:
        raise BnbError('Le mot de passe doit contenir au moins 8 caractères.')
    if Shop.objects.filter(name__iexact=name).exists():
        raise BnbError('Une boutique porte déjà ce nom sur BNB : choisissez-en un autre.')
    key = login_key(phone)
    if User.objects.filter(username=key).exists():
        raise BnbError('Ce numéro a déjà un accès : connectez-vous.')
    stype = data.get('type') if data.get('type') in C.TYPES else 'detail'
    plan = data.get('plan') if data.get('plan') in C.PLAN_ORDER else 'essentiel'
    pays = [p for p in data.get('pays', []) if p in dict(C.PAY_CHOICES)] or ['mobile', 'livraison', 'retrait']
    with transaction.atomic():
        acct = Account.objects.create(name=name, owner=owner, phone=phone, plan_id=plan, terms_version=data.get('terms', '')[:10],
                                      terms_at=now() if data.get('terms') else None, phone_verified=bool(data.get('phone_verified')))
        shop = Shop.objects.create(account=acct, name=name, type=stype, sector=data.get('sector', '')[:30], commune=data.get('commune') if data.get('commune') in C.COMMUNES else 'Gombe',
                                   phone=phone, color=data.get('color') or C.PALETTE[0], desc=data.get('desc', '').strip()[:600] or f'Boutique à {data.get("commune", "Kinshasa")}.',
                                   pays=pays, status='attente')
        user = User.objects.create_user(username=key, password=password, kind='shop', role='proprietaire', account=acct,
                                        display_name=owner, phone=phone)
        TeamMember.objects.create(shop=shop, name=owner, role='proprietaire', phone=phone, user=user)
    if files:
        from . import documents
        for kind, blob, ext, fname in files:
            documents.store(acct, shop, kind, blob, ext, fname, by=owner)
        audit(user, 'Inscription avec documents', shop.name, ', '.join(C.DOC_NAME[k] for k, *_ in files))
    return user, shop


def add_establishment(acct, data, user=None):
    if not can_add_shop(acct):
        raise BnbError(f'Forfait {acct.plan.name} : {plural(acct.plan.max_shops, "établissement")} au maximum. Passez au forfait supérieur pour en ajouter.')
    name = data.get('name', '').strip()
    if not name:
        raise BnbError('Indiquez le nom de l’établissement.')
    if len(digits(data.get('phone', ''))) < 9:
        raise BnbError('Indiquez un téléphone valide.')
    if Shop.objects.filter(name__iexact=name).exists():
        raise BnbError('Un établissement porte déjà ce nom sur BNB.')
    stype = data.get('type') if data.get('type') in C.ETYPES else 'detail'
    first = acct.shops.order_by('created').first()
    shop = Shop.objects.create(account=acct, name=name, type=stype, commune=data.get('commune') if data.get('commune') in C.COMMUNES else 'Gombe',
                               phone=data.get('phone', '').strip(), color=data.get('color') or C.PALETTE[acct.shops.count() % len(C.PALETTE)],
                               desc=data.get('desc', '').strip()[:600], status='attente', listed=stype != 'depot',
                               kyc=dict(first.kyc) if first else {}, pays=list(first.pays) if first else [])
    if acct.owner:
        TeamMember.objects.create(shop=shop, name=acct.owner, role='proprietaire', phone=acct.phone)
    return shop


def make_agent_code():
    import secrets
    return f'{secrets.randbelow(1000000):06d}'


def create_agent(name, phone, vehicle='moto', commune='Gombe', owner='bnb', account=None, shop=None, by=''):
    """Nouveau livreur : un numéro de téléphone par livreur (identifiant de connexion LivBNB), code envoyé par SMS."""
    name, p9 = (name or '').strip(), phone9(phone)
    if not name or len(p9) < 9:
        raise BnbError('Indiquez le nom et le téléphone du livreur.')
    if any(phone9(x.phone) == p9 for x in Agent.objects.filter(phone__endswith=p9[-4:])):
        raise BnbError('Ce numéro est déjà celui d’un livreur LivBNB.')
    a = Agent(name=name[:160], phone=phone.strip()[:40], vehicle=vehicle if vehicle in C.VEH else 'moto', commune=commune if commune in C.COMMUNES else 'Gombe',
              owner=owner, account=account, shop=shop, created_by=by[:160])
    code = new_agent_code(a, save=False)
    a.save()
    _send_agent_code(a, code)
    return a, code


def new_agent_code(a, save=True):
    """Nouveau code LivBNB : seule son empreinte est gardée ; les anciennes connexions et jetons GPS sont révoqués."""
    code = make_agent_code()
    a.set_code(code)
    a.token_gen = (a.token_gen or 0) + 1
    if save:
        a.save(update_fields=['code', 'token_gen'])
        _send_agent_code(a, code)
    return code


def _send_agent_code(a, code):
    notify.send(a.phone, f'BNB LivBNB : votre code de connexion est {code}. Connectez-vous avec votre numéro et ce code. '
                         f'Ne le donnez à personne.', 'code_livreur', secret=code)


def create_staff_login(name, role, phone, password, kind='admin', account=None, shop=None):
    from .utils import login_key
    key = login_key(phone)
    if len(key) < 6:
        raise BnbError('Téléphone ou e-mail invalide.')
    if len(password or '') < 8:
        raise BnbError('Le mot de passe provisoire doit contenir au moins 8 caractères.')
    if User.objects.filter(username=key).exists():
        raise BnbError('Ce téléphone a déjà un accès.')
    return User.objects.create_user(username=key, password=password, kind=kind, role=role, display_name=name.strip(),
                                    phone=phone.strip(), account=account, shop=shop)


def cfg():
    return PlatformConfig.cached()
