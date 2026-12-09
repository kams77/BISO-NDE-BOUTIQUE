"""Paiements Mobile Money réels avec pawaPay, suivis jusqu'à leur état final.

- Encaissement (dépôt) : le client valide le paiement sur son téléphone (code PIN). L'argent arrive sur le compte
  marchand pawaPay de BNB. Les commandes ne sont confirmées à la boutique qu'une fois le paiement COMPLETED.
- Versement : retrait d'une boutique vers son numéro Mobile Money, paiement d'un livreur, remboursement d'un client
  qui avait payé en espèces.
- Remboursement : rend tout ou partie d'un dépôt au client (commande annulée, délai dépassé, litige).

Chaque opération est enregistrée (table Payment) avant l'appel à pawaPay. L'état final arrive par le rappel de pawaPay
ou par la vérification régulière du planificateur (bnb_worker) ; dans les deux cas BNB relit l'état auprès de l'API.
Les effets (commande payée, retrait exécuté, remboursement noté) ne s'appliquent qu'une fois (champ « applied »)."""
import logging
import uuid
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from . import pawapay as P
from .errors import BnbError
from .models import Order, Payment, WalletEntry
from .utils import fmt_money

log = logging.getLogger('bnb.payments')

STATE = {'ACCEPTED': 'accepte', 'ENQUEUED': 'accepte', 'PROCESSING': 'en_cours', 'IN_RECONCILIATION': 'en_cours',
         'COMPLETED': 'reussi', 'FAILED': 'echoue'}


def _now():
    return timezone.now()


def _backoff(p):
    """Prochaine vérification : 30 s, 1 min, 2 min… jusqu'à 30 min entre deux questions à pawaPay."""
    return _now() + timedelta(seconds=min(30 * (2 ** min(p.checks, 6)), 1800))


def masked(msisdn):
    d = str(msisdn or '')
    return f'+{d[:3]} {d[3:5]}• ••• {d[-2:]}' if len(d) >= 9 else d


# ---------------------------------------------------------------- lancement

def deposit(amount, phone, operator, purpose, label, shop=None, orders=(), by=''):
    """Demande de paiement envoyée sur le téléphone du payeur. Renvoie l'opération (état « accepte » ou « cree »)."""
    msisdn = P.msisdn(phone)
    provider = P.predict_provider(msisdn) or P.provider_for(operator)
    if not provider:
        raise BnbError('Choisissez l’opérateur Mobile Money.')
    p = Payment.objects.create(id=str(uuid.uuid4()), kind='depot', purpose=purpose, amount=amount, provider=provider, phone=msisdn,
                               label=label[:200], shop=shop, by=by[:160], next_check=_now() + timedelta(seconds=45))
    if orders:
        Order.objects.filter(pk__in=[o.pk for o in orders]).update(payment=p, pay_state='attente')
    body = P.deposit_body(p.id, amount, msisdn, provider, label, client_ref=label, metadata=[{'bnb': purpose}])
    try:
        st, code, msg = P.initiate('depot', body)
    except P.Unreachable as e:  # l'appel est peut-être arrivé : le planificateur demandera l'état à pawaPay
        Payment.objects.filter(pk=p.pk).update(failure=str(e)[:300])
        return p
    if st in ('ACCEPTED', 'DUPLICATE_IGNORED'):
        Payment.objects.filter(pk=p.pk).update(status='accepte', next_check=_now() + timedelta(seconds=20))
        p.status = 'accepte'
        return p
    p.status, p.failure, p.done_at = 'rejete', P.reason(code, msg), _now()
    p.save(update_fields=['status', 'failure', 'done_at', 'updated'])
    _finish(p)
    raise BnbError(f'Paiement refusé : {p.failure}.')


def payout(amount, phone, operator, purpose, label, shop=None, agent=None, order=None, by=''):
    """Prépare un versement (dans la transaction de l'appelant) ; il part chez pawaPay dès la transaction validée."""
    msisdn = P.msisdn(phone)
    p = Payment.objects.create(id=str(uuid.uuid4()), kind='versement', purpose=purpose, amount=amount, phone=msisdn,
                               provider=P.provider_for(operator), label=label[:200], shop=shop, agent=agent, order=order, by=by[:160],
                               next_check=_now() + timedelta(minutes=2))
    transaction.on_commit(lambda: send(p.id))
    return p


def refund(dep, amount, order=None, label='', by=''):
    """Prépare le remboursement (total ou partiel) d'un dépôt réussi ; il part chez pawaPay après la transaction."""
    if not dep or dep.kind != 'depot' or dep.status != 'reussi':
        raise BnbError('Aucun paiement Mobile Money réussi à rembourser pour cette commande.')
    done = sum((r.amount for r in dep.refunds.exclude(status__in=('echoue', 'rejete'))), Decimal('0'))
    if amount <= 0 or done + amount > dep.amount:
        raise BnbError(f'Remboursement impossible : il reste {fmt_money(dep.amount - done)} remboursables sur ce paiement.')
    p = Payment.objects.create(id=str(uuid.uuid4()), kind='remboursement', purpose='remboursement', amount=amount, deposit=dep,
                               order=order, phone=dep.phone, provider=dep.provider, shop=order.shop if order else dep.shop,
                               label=(label or f'Remboursement {order.num if order else ""}')[:200], by=by[:160],
                               next_check=_now() + timedelta(minutes=2))
    transaction.on_commit(lambda: send(p.id))
    return p


def send(pid):
    """Envoie à pawaPay un versement ou un remboursement préparé. Sans réponse, le planificateur réessaie."""
    p = Payment.objects.filter(pk=pid, status='cree').exclude(kind='depot').first()
    if not p:
        return None
    try:
        if p.kind == 'versement':
            if not p.provider:
                p.provider = P.predict_provider(p.phone)
                if not p.provider:
                    raise P.Unreachable('opérateur du numéro inconnu pour le moment')
            body = P.payout_body(p.id, p.amount, p.phone, p.provider, p.label, client_ref=p.label)
        else:
            body = P.refund_body(p.id, p.deposit_id, p.amount, client_ref=p.label)
        st, code, msg = P.initiate(p.kind, body)
    except (P.Unreachable, P.PawaPayError) as e:
        p.checks += 1
        p.failure, p.next_check = str(e)[:300], _backoff(p)
        p.save(update_fields=['provider', 'failure', 'next_check', 'checks', 'updated'])
        return p
    if st in ('ACCEPTED', 'ENQUEUED', 'DUPLICATE_IGNORED'):
        p.status, p.failure, p.next_check = 'accepte', '', _now() + timedelta(seconds=30)
        p.save(update_fields=['provider', 'status', 'failure', 'next_check', 'updated'])
        return p
    p.status, p.failure, p.done_at = 'rejete', P.reason(code, msg), _now()
    p.save(update_fields=['provider', 'status', 'failure', 'done_at', 'updated'])
    _finish(p)
    return p


# ---------------------------------------------------------------- suivi

def refresh(p, force=False):
    """Demande l'état de l'opération à pawaPay (au plus une fois par période d'attente, sauf force=True)."""
    if not p.is_open or (not force and p.next_check and p.next_check > _now()):
        return p
    try:
        data = P.fetch(p.kind, p.id)
    except (P.Unreachable, P.PawaPayError) as e:
        p.checks += 1
        Payment.objects.filter(pk=p.pk).update(checks=p.checks, next_check=_backoff(p), failure=str(e)[:300])
        return p
    if data is None:  # pawaPay ne connaît pas l'opération
        if p.status == 'cree' and p.kind != 'depot':
            return send(p.id) or p  # jamais arrivée chez pawaPay : on l'envoie (même identifiant, aucun doublon possible)
        if p.status == 'cree' or p.checks >= 8:
            p.status, p.failure, p.done_at = 'echoue', 'opération inconnue de pawaPay (jamais lancée)', _now()
            p.save(update_fields=['status', 'failure', 'done_at', 'updated'])
            _finish(p)
            return p
        p.checks += 1
        Payment.objects.filter(pk=p.pk).update(checks=p.checks, next_check=_backoff(p))
        return p
    return apply(p, data)


def apply(p, data):
    """Applique l'état renvoyé par l'API pawaPay (jamais celui d'un rappel non vérifié)."""
    st = STATE.get(str(data.get('status', '')).upper())
    if not st:
        return p
    with transaction.atomic():
        p = Payment.objects.select_for_update().get(pk=p.pk)
        if not p.is_open:
            return p
        p.provider_ref = str(data.get('providerTransactionId') or p.provider_ref)[:120]
        if st in ('reussi', 'echoue'):
            p.status, p.done_at = st, _now()
            if st == 'echoue':
                fr = data.get('failureReason') or {}
                p.failure = P.reason(fr.get('failureCode'), fr.get('failureMessage'))[:300]
            else:
                p.failure = ''
                got = data.get('amount')
                if got is not None and Decimal(str(got)) != p.amount:
                    p.failure = f'Montant confirmé par pawaPay ({got}) différent du montant demandé : à vérifier par la finance.'
                    log.error('pawaPay %s : montant %s au lieu de %s', p.id, got, p.amount)
        else:
            p.status = st
            p.checks += 1
            p.next_check = _backoff(p)
        p.save()
    if p.status in ('reussi', 'echoue'):
        _finish(p)
    return p


def check_due(limit=50):
    """Tâche du planificateur : opérations en attente dont la vérification est due (et envois à reprendre)."""
    n = 0
    for p in Payment.objects.filter(status__in=('cree', 'accepte', 'en_cours'), next_check__lte=_now()).order_by('next_check')[:limit]:
        if p.status == 'cree' and p.kind != 'depot' and p.checks == 0:
            send(p.id)
        else:
            refresh(p, force=True)
        n += 1
    return n


# ---------------------------------------------------------------- effets de l'état final

def _finish(p):
    """Effets de l'état final, appliqués une seule fois."""
    if p.status == 'reussi' and p.failure:  # montant différent : la finance décide, rien n'est appliqué automatiquement
        _alert(p, 'Montant pawaPay à vérifier')
        return
    if Payment.objects.filter(pk=p.pk, applied=False).update(applied=True) == 0:
        return
    ok = p.status == 'reussi'
    try:
        if p.kind == 'depot' and p.purpose == 'commande':
            _orders_paid(p) if ok else _orders_failed(p)
        elif p.kind == 'depot' and p.purpose == 'recharge':
            if ok and p.shop:
                from .services import add_entry
                add_entry(p.shop, 'recharge', f'Rechargement Mobile Money · {masked(p.phone)}', p.amount, ref=p.id)
        elif p.kind == 'versement' and p.purpose == 'retrait':
            _withdrawal_done(p, ok)
        elif p.kind == 'versement' and p.purpose == 'livreur':
            from . import delivery
            delivery.payout_done(p, ok)
        elif p.kind in ('remboursement', 'versement') and p.purpose == 'remboursement':
            _refund_done(p, ok)
    except Exception:
        Payment.objects.filter(pk=p.pk).update(applied=False)  # le planificateur réessaiera
        raise


def _orders_paid(p):
    from . import notify
    from .services import dispatch
    for o in p.orders.select_related('shop'):
        if o.status == 'annulee':  # annulée entre-temps (délai) : le client est remboursé
            o.paid, o.pay_state = True, 'paye'
            o.save(update_fields=['paid', 'pay_state'])
            refund_order(o, 'Commande annulée avant la confirmation du paiement')
            continue
        o.paid, o.pay_state, o.pay_ref = True, 'paye', (p.provider_ref or p.id)[:60]
        o.log(f'Paiement Mobile Money reçu par pawaPay ({fmt_money(o.total)})')
        o.save(update_fields=['paid', 'pay_state', 'pay_ref', 'liv_log'])
        if o.needs_delivery and o.liv in ('', 'aucun'):
            dispatch(o)
        notify.event('order_new', order=o)


def _orders_failed(p):
    from . import notify
    from .services import cancel_unpaid
    for o in p.orders.select_related('shop'):
        if o.status == 'nouvelle' and not o.paid:
            cancel_unpaid(o, p.failure or 'paiement non abouti')
            notify.event('payment_failed', order=o, msg=p.failure)


def _withdrawal_done(p, ok):
    from .services import add_entry
    e = WalletEntry.objects.filter(ref=p.id, type='retrait').first()
    if ok:
        if e:
            WalletEntry.objects.filter(pk=e.pk).update(status='execute')
        return
    if e:
        WalletEntry.objects.filter(pk=e.pk).update(status='echoue')
    if p.shop:
        add_entry(p.shop, 'annulation', f'Retrait échoué ({p.failure}) : montant rendu', p.amount, ref=p.id)
    _alert(p, 'Retrait échoué')


def _refund_done(p, ok):
    from . import notify
    o = p.order
    if o:
        if ok:
            full = sum((r.amount for r in o.refund_payments.filter(status='reussi')), Decimal('0')) >= (o.total if o.status == 'livree' else o.amount_due)
            o.log(f'Client remboursé de {fmt_money(p.amount)} par pawaPay')
            if full:
                o.pay_state = 'rembourse'
        else:
            o.log(f'Remboursement de {fmt_money(p.amount)} échoué ({p.failure}) : la finance BNB le relance')
        o.save(update_fields=['liv_log', 'pay_state'])
    if ok:
        notify.event('refund_done', order=o, msg=p)
    else:
        _alert(p, 'Remboursement échoué')


def _alert(p, title):
    from .models import AuditLog
    AuditLog.objects.create(actor='pawaPay', action=title[:160], target=p.id, detail=f'{p.label} · {fmt_money(p.amount)} · {p.failure}'[:400])
    log.error('%s : %s %s (%s)', title, p.id, p.label, p.failure)


def refund_order(o, why, amount=None, by=''):
    """Rembourse une commande payée : remboursement du dépôt pawaPay (ou versement au client si payé en espèces)."""
    amount = amount or (o.total if o.status == 'livree' else o.amount_due)  # livrée : les frais de livraison restent dus
    if o.pay == 'mobile':
        if o.payment_id and o.payment.status == 'reussi':
            return refund(o.payment, amount, order=o, label=f'Remboursement {o.num}', by=by)
        # paiement antérieur à pawaPay (aucune opération enregistrée) : rien n'est versé automatiquement
        from .models import AuditLog
        AuditLog.objects.create(actor='pawaPay', action='Remboursement à traiter par la finance', target=o.num,
                                detail=f'{why} · {fmt_money(amount)} · aucun paiement pawaPay enregistré pour cette commande')
        return None
    return payout(amount, o.customer_phone, '', 'remboursement', f'Remboursement {o.num}', shop=o.shop, order=o, by=by)


def retry(p, user=None):
    """Relance un remboursement échoué (nouvelle opération pawaPay, même montant, même bénéficiaire)."""
    if p.status not in ('echoue', 'rejete') or p.purpose != 'remboursement':
        raise BnbError('Seul un remboursement échoué peut être relancé (un retrait échoué est déjà rendu au portefeuille).')
    if p.refunds.exists() or Payment.objects.filter(label=p.label, purpose='remboursement', created__gt=p.created).exclude(status__in=('echoue', 'rejete')).exists():
        raise BnbError('Ce remboursement a déjà été relancé.')
    by = user.label if user else ''
    with transaction.atomic():
        if p.kind == 'remboursement':
            return refund(p.deposit, p.amount, order=p.order, label=p.label, by=by)
        return payout(p.amount, p.phone, P.OPERATOR_OF.get(p.provider, ''), 'remboursement', p.label, shop=p.shop, order=p.order, by=by)
