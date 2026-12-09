"""Livraison LivBNB : frais payés par le client, gains et versements des livreurs, espèces encaissées à la livraison,
code de remise envoyé au client et preuve de livraison (position GPS et photo).

Règles d'argent :
- Le client paie les frais de livraison en plus des articles (calculés selon la distance par la route).
- Livreur BNB : il gagne sa part des frais (Réglages, 80 % par défaut), versée sur son Mobile Money par pawaPay.
  En espèces, il garde les frais encaissés : sa part est déjà dans sa poche, la part de BNB est déduite de ses gains.
- Livreur d'une boutique : les frais reviennent à la boutique (crédités si payés par Mobile Money).
- Espèces des articles : le livreur les remet à la boutique, qui confirme la remise. Au-delà du plafond (150 $ par défaut)
  ou du délai (24 h), le livreur ne reçoit plus de commandes payées en espèces."""
import hashlib
import logging
import secrets
from datetime import timedelta
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.translation import gettext as _

from . import geo
from .errors import BnbError
from .models import AgentEntry, Agent, Order, PlatformConfig
from .utils import fmt_money, r2

log = logging.getLogger('bnb.delivery')
D0 = Decimal('0')
HALF = Decimal('0.5')


def cfg():
    return PlatformConfig.cached()


# ---------------------------------------------------------------- frais de livraison

def fee(shop, commune, lat=None, lng=None, bulky=False):
    """Frais payés par le client : prise en charge + prix au km (par la route), bornés, arrondis au demi-dollar supérieur."""
    c = cfg()
    dest = None
    if lat not in (None, '') and lng not in (None, ''):
        p = geo.valid_kin(lat, lng)
        dest = {'lat': p[0], 'lng': p[1]} if p else None
    dest = dest or geo.ll_of(commune)
    km = Decimal(str(round(geo.road_km(geo.shop_ll(shop), dest), 2)))
    v = c.delivery_base + c.delivery_per_km * km
    v = max(c.delivery_min, min(c.delivery_max, v))
    if bulky:
        v += c.delivery_bulky
    v = (v / HALF).to_integral_value(rounding=ROUND_CEILING) * HALF
    return r2(v), km


# ---------------------------------------------------------------- relevé du livreur

def earnings(agent):
    """Ce que BNB doit au livreur (gains moins frais gardés en espèces moins versements)."""
    v = agent.entries.filter(kind__in=('gain', 'frais', 'versement', 'annulation')).aggregate(s=Sum('amount'))['s']
    return v or D0


def cash_held(agent):
    """Espèces des clients encore entre les mains du livreur."""
    v = agent.entries.filter(kind__in=('encaisse', 'remis')).aggregate(s=Sum('amount'))['s']
    return v or D0


def cash_late(agent):
    """Encaissements non remis au-delà du délai de remise."""
    lim = timezone.now() - timedelta(hours=cfg().cash_due_hours)
    return Order.objects.filter(agent=agent, pay='livraison', liv='validee', cash_remitted_at=None, validated_at__lt=lim).exists()


def can_take_cash(agent):
    """Le livreur peut prendre une commande payée en espèces : il garde moins que le plafond et n'a pas de remise en retard."""
    return cash_held(agent) < cfg().cod_cap and not cash_late(agent)


def _entry(agent, kind, amount, label, order=None, shop=None, payment=None, by=''):
    return AgentEntry.objects.create(agent=agent, kind=kind, amount=r2(amount), label=label[:200], order=order, shop=shop,
                                     payment=payment, by=by[:160])


def settle(o):
    """Livraison validée : gain du livreur, frais, espèces encaissées (appelé une seule fois, à la validation)."""
    from .services import add_entry
    a = o.agent
    if not a:
        return
    f = o.delivery_fee or D0
    if a.owner == 'bnb':
        gain = r2(f * cfg().agent_share / 100)
        o.agent_gain = gain
        if gain:
            _entry(a, 'gain', gain, f'Livraison {o.num}', order=o)
        if o.pay == 'livraison' and f:
            _entry(a, 'frais', -f, f'Frais de livraison {o.num} encaissés en espèces', order=o)
        if o.pay == 'livraison':
            _entry(a, 'encaisse', o.total, f'Espèces de {o.num} à remettre à {o.shop.name}', order=o, shop=o.shop)
    else:
        o.agent_gain = None  # livreur de la boutique : la boutique le rémunère elle-même
        if o.pay == 'mobile' and f:
            add_entry(o.shop, 'livraison', f'Frais de livraison {o.num} (votre livreur)', f, ref=o.id)
        if o.pay == 'livraison':
            _entry(a, 'encaisse', o.total + f, f'Espèces de {o.num} à remettre à {o.shop.name}', order=o, shop=o.shop)
    o.save(update_fields=['agent_gain'])


def remit(o, user):
    """La boutique confirme avoir reçu du livreur les espèces de la commande."""
    with transaction.atomic():
        o = Order.objects.select_for_update().get(pk=o.pk)
        if o.cash_remitted_at or o.pay != 'livraison' or o.liv != 'validee' or not o.agent_id:
            raise BnbError('Rien à recevoir pour cette commande.')
        got = o.agent.entries.filter(order=o, kind='encaisse').aggregate(s=Sum('amount'))['s'] or D0
        o.cash_remitted_at = timezone.now()
        o.log(f'Espèces ({fmt_money(got)}) remises par {o.agent.name} à la boutique, confirmé par {user.label}')
        o.save(update_fields=['cash_remitted_at', 'liv_log'])
        if got:
            _entry(o.agent, 'remis', -got, f'Espèces de {o.num} remises à {o.shop.name}', order=o, shop=o.shop, by=user.label)
    return o


def cash_to_receive(shop):
    return (Order.objects.filter(shop=shop, pay='livraison', liv='validee', cash_remitted_at=None).exclude(agent=None)
            .select_related('agent').order_by('validated_at'))


def agent_stats(agent, days=30):
    """Performance d'un livreur : livraisons, note moyenne des clients, durée moyenne, missions refusées ou expirées."""
    from django.db.models import Avg, Count
    since = timezone.now() - timedelta(days=days)
    done = Order.objects.filter(agent=agent, liv='validee', validated_at__gte=since)
    rated = done.exclude(agent_stars=None).aggregate(n=Count('id'), a=Avg('agent_stars'))
    mins = [(o.validated_at - o.taken_at).total_seconds() / 60 for o in done.exclude(taken_at=None).only('validated_at', 'taken_at')]
    tried = Order.objects.filter(created__gte=since, tried__contains=[agent.id]).count() if _json_contains() else 0
    far = done.filter(pod_dist__gt=500).count()
    return {'n': done.count(), 'stars': round(rated['a'], 1) if rated['a'] else None, 'rated': rated['n'],
            'minutes': round(sum(mins) / len(mins)) if mins else None, 'missed': max(0, tried - done.count()), 'far': far,
            'gains': done.aggregate(s=Sum('agent_gain'))['s'] or D0}


def _json_contains():
    from django.db import connection
    return connection.vendor in ('postgresql', 'mysql') or connection.features.supports_json_field_contains


def rate_agent(o, phone, stars, comment=''):
    """Note du livreur par le client, une fois la livraison validée (1 à 5 étoiles)."""
    from .utils import phone9
    try:
        stars = int(stars)
    except (TypeError, ValueError):
        stars = 0
    if phone9(o.customer_phone) != phone9(phone) or o.liv != 'validee' or not o.agent_id:
        raise BnbError(_('Vous ne pouvez noter que le livreur de votre propre commande livrée.'))
    if o.agent_stars:
        raise BnbError(_('Vous avez déjà noté ce livreur.'))
    if not 1 <= stars <= 5:
        raise BnbError(_('Choisissez une note de 1 à 5 étoiles.'))
    o.agent_stars, o.agent_comment = stars, (comment or '').strip()[:300]
    o.save(update_fields=['agent_stars', 'agent_comment'])
    return o


# ---------------------------------------------------------------- versements aux livreurs

def set_pay_number(agent, phone, operator):
    from . import pawapay
    agent.pay_phone, agent.pay_op = pawapay.msisdn(phone), operator if operator in pawapay.PROVIDERS else ''
    if not agent.pay_op:
        raise BnbError('Choisissez l’opérateur Mobile Money.')
    agent.save(update_fields=['pay_phone', 'pay_op'])


def pay_agent(agent, user=None):
    """Verse au livreur BNB tous ses gains disponibles (pawaPay)."""
    from . import pawapay, payments
    if agent.owner != 'bnb':
        raise BnbError('Ce livreur est payé par sa boutique.')
    if not agent.pay_phone:
        raise BnbError(f'{agent.name} n’a pas de numéro Mobile Money pour ses gains.')
    if not pawapay.configured():
        raise BnbError('pawaPay n’est pas configuré : versement impossible.')
    with transaction.atomic():
        Agent.objects.select_for_update().get(pk=agent.pk)
        amount = r2(earnings(agent))
        if amount <= 0:
            raise BnbError('Aucun gain à verser.')
        p = payments.payout(amount, agent.pay_phone, agent.pay_op, 'livreur', f'Gains LivBNB {agent.name}', agent=agent,
                            by=user.label if user else 'Planificateur')
        _entry(agent, 'versement', -amount, f'Versement Mobile Money {p.id[:8]}', payment=p, by=user.label if user else '')
    return p


def payout_done(p, ok):
    """Résultat d'un versement à un livreur : en cas d'échec, le montant revient sur son relevé."""
    if not ok and p.agent_id:
        _entry(p.agent, 'annulation', p.amount, f'Versement échoué ({p.failure}) : montant rendu', payment=p)


def weekly_payouts():
    """Tâche du planificateur : chaque lundi à partir de 8 h, versement des gains des livreurs BNB (au-dessus du minimum)."""
    from . import pawapay
    loc = timezone.localtime()
    if loc.weekday() != 0 or loc.hour < 8 or not pawapay.configured():
        return 'pas de versement aujourd’hui'
    n, since = 0, timezone.now() - timedelta(days=6)
    for a in Agent.objects.filter(owner='bnb', status='actif').exclude(pay_phone=''):
        if a.entries.filter(kind='versement', created__gte=since).exists() or earnings(a) < cfg().agent_payout_min:
            continue
        try:
            pay_agent(a)
            n += 1
        except BnbError as e:
            log.warning('Versement livreur %s impossible : %s', a.name, e)
    return f'{n} livreur(s) payé(s)'


# ---------------------------------------------------------------- code de remise

def _hash_code(o, code):
    return hashlib.sha256(f'{o.id}:{code}:{settings.SECRET_KEY}'.encode()).hexdigest()


def send_handover_code(o):
    """Code à 4 chiffres envoyé au client quand le livreur prend le colis : il le donne au livreur à la remise."""
    from . import notify
    code = f'{secrets.randbelow(10000):04d}'
    o.handover_hash, o.handover_tries = _hash_code(o, code), 0
    o.save(update_fields=['handover_hash', 'handover_tries'])
    from django.utils import translation
    with translation.override(o.lang or 'fr'):
        txt = _('BNB : code de remise de votre commande {num} : {code}. Donnez-le au livreur seulement quand vous avez le colis en main.')
    n = notify.send(o.customer_phone, txt.format(num=o.num, code=code), 'code_remise', secret=code)
    return n


def check_handover_code(o, code):
    if not o.handover_hash:
        return True  # commande antérieure au code de remise
    if o.handover_tries >= 5:
        raise BnbError(_('Trop de codes faux : le client doit demander un nouveau code dans « Suivre une commande », ou appelez le support.'))
    if secrets.compare_digest(o.handover_hash, _hash_code(o, (code or '').strip())):
        return True
    Order.objects.filter(pk=o.pk).update(handover_tries=o.handover_tries + 1)
    o.handover_tries += 1
    if o.handover_tries >= 5:
        from .models import AuditLog
        AuditLog.objects.create(actor='LivBNB', action='Code de remise bloqué (5 erreurs)', target=o.num, detail=o.agent.name if o.agent else '')
    raise BnbError(_('Code de remise incorrect : demandez au client le code reçu par SMS.'))


# ---------------------------------------------------------------- preuve de livraison

def proof_dir():
    return Path(settings.PRIVATE_ROOT) / 'preuves'


def save_proof(o, lat, lng, acc, photo=None):
    """Position GPS au moment de la remise (et distance à l'adresse) et photo facultative, gardée dans le dossier privé."""
    try:
        lat, lng = float(lat), float(lng)
    except (TypeError, ValueError):
        lat = lng = None
    a = o.agent
    if lat is None and a and a.gps_on():  # application Android : dernière position GPS envoyée (moins de 2 minutes)
        lat, lng, acc = a.lat, a.lng, a.acc
    if lat is not None and geo.valid_kin(lat, lng):
        o.pod_lat, o.pod_lng = round(lat, 6), round(lng, 6)
        try:
            o.pod_acc = int(min(float(acc or 0), 99999)) or None
        except (TypeError, ValueError):
            o.pod_acc = None
        o.pod_dist = int(geo.km_between({'lat': lat, 'lng': lng}, geo.dest_ll(o)) * 1000)
    if photo:
        from .images import BadImage, process
        try:
            data = process(photo)[0].read()  # vraie image, métadonnées retirées, réduite
        except BadImage as e:
            raise BnbError(str(e))
        proof_dir().mkdir(parents=True, exist_ok=True)
        name = f'{o.id}-{secrets.token_hex(6)}.jpg'
        (proof_dir() / name).write_bytes(data)
        o.pod_photo = name


def purge_proofs(before):
    """Photos de remise effacées après 6 mois (la position et la distance restent sur la commande)."""
    n = 0
    for o in Order.objects.exclude(pod_photo='').filter(validated_at__lt=before):
        f = proof_dir() / o.pod_photo
        if f.exists():
            f.unlink()
        Order.objects.filter(pk=o.pk).update(pod_photo='')
        n += 1
    return n


def proof_bytes(o):
    f = proof_dir() / o.pod_photo if o.pod_photo else None
    return f.read_bytes() if f and f.exists() else None

