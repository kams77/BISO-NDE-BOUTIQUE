"""Planificateur de BNB (commande bnb_worker, service « worker » de docker-compose).

Chaque tâche a son intervalle ; son dernier passage, sa réussite ou son erreur sont notés (table Job, Console >
Supervision). Plusieurs planificateurs peuvent tourner : une tâche n'est prise que par un seul (réservation en base).
Après 3 échecs de suite, l'équipe technique est prévenue par SMS (BNB_ALERT_PHONES)."""
import logging
from datetime import timedelta
from decimal import Decimal

from django.core.cache import cache
from django.db import close_old_connections
from django.db.models import F, Q, Sum
from django.utils import timezone

log = logging.getLogger('bnb.worker')


def _now():
    return timezone.now()


# ---------------------------------------------------------------- tâches

def heartbeat():
    return 'ok'


def sms():
    from . import notify
    return f'{notify.process_queue()} message(s)'


def paiements():
    from . import payments
    return f'{payments.check_due()} opération(s) vérifiée(s)'


def missions():
    from . import services as S
    S.expire_offers()
    return 'ok'


def sequestre():
    """Commande payée et pas livrée après le délai (Réglages, 14 jours par défaut) : annulée et client remboursé.
    Si le livreur a déjà le colis, rien n'est annulé automatiquement : le support est alerté."""
    from . import services as S
    from .models import AuditLog, Order
    lim = _now() - timedelta(days=S.cfg().escrow_days)
    done, held = 0, 0
    for o in Order.objects.filter(paid=True, created__lt=lim).exclude(status__in=('livree', 'annulee')).select_related('shop')[:50]:
        if o.disputes.filter(status='ouvert').exists():
            continue  # le support décide
        if o.liv in ('enroute', 'recue', 'validee'):
            held += 1
            if not AuditLog.objects.filter(action='Commande payée en retard, colis chez le livreur', target=o.num).exists():
                AuditLog.objects.create(actor='Planificateur', action='Commande payée en retard, colis chez le livreur', target=o.num,
                                        detail=f'{o.shop.name} · livreur {o.agent.name if o.agent else "?"} : à traiter par le support')
            continue
        o.log(f'Pas livrée sous {S.cfg().escrow_days} jours : annulée automatiquement, client remboursé')
        o.save(update_fields=['liv_log'])
        S.order_step(o, 'annulee', by_system=True)
        AuditLog.objects.create(actor='Planificateur', action='Commande annulée et remboursée (délai dépassé)', target=o.num, detail=o.shop.name)
        done += 1
    if done:
        log.info('%s commande(s) remboursée(s) automatiquement', done)
    return f'{done} remboursée(s), {held} chez un livreur'


def resumes():
    from io import StringIO
    from django.core.management import call_command
    out = StringIO()
    call_command('bnb_resumes', stdout=out)
    return out.getvalue().strip()[:200]


def sauvegarde():
    """Sauvegarde chiffrée chaque nuit (à partir de 2 h), copiée hors du serveur."""
    import os
    from io import StringIO
    from django.core.management import call_command
    out = StringIO()
    call_command('bnb_backup', keep=int(os.environ.get('BNB_BACKUP_KEEP', '14') or 14), stdout=out)
    return out.getvalue().strip()[:200]


def purge():
    """Durées de conservation (voir « Vos données personnelles ») : rien n'est gardé plus longtemps que nécessaire."""
    from django.contrib.sessions.models import Session
    from .models import Agent, AuditLog, ErrorEvent, Notice, Order, UserDevice
    now = _now()
    n = {}
    n['sms'] = Notice.objects.filter(created__lt=now - timedelta(days=180)).delete()[0]
    n['erreurs'] = ErrorEvent.objects.filter(last__lt=now - timedelta(days=90)).delete()[0]
    n['sessions'] = Session.objects.filter(expire_date__lt=now).delete()[0]
    n['appareils'] = UserDevice.objects.filter(last_seen__lt=now - timedelta(days=180)).delete()[0]
    n['gps'] = Agent.objects.filter(gps_at__lt=now - timedelta(days=30)).exclude(lat=None).update(lat=None, lng=None, acc=None)
    n['positions'] = Order.objects.filter(status__in=('livree', 'annulee'), created__lt=now - timedelta(days=90)).exclude(dest_lat=None).update(dest_lat=None, dest_lng=None)
    n['adresses'] = Order.objects.filter(status__in=('livree', 'annulee'), created__lt=now - timedelta(days=365)).exclude(customer_addr='').update(customer_addr='')
    n['journal'] = AuditLog.objects.filter(t__lt=now - timedelta(days=5 * 365)).delete()[0]
    from . import delivery
    n['preuves'] = delivery.purge_proofs(now - timedelta(days=180))
    return ', '.join(f'{k} {v}' for k, v in n.items() if v) or 'rien à effacer'


def anomalies():
    """Signaux d'alerte de la dernière heure : remboursements ou retraits inhabituels, paiements qui échouent en masse,
    SMS bloqués, erreurs en rafale, relevé altéré, planificateur en panne. Chaque alerte part au plus une fois par 6 h."""
    from .models import ErrorEvent, Notice, Payment, WalletEntry
    now, h1, d1 = _now(), _now() - timedelta(hours=1), _now() - timedelta(days=1)
    found = []
    ref = Payment.objects.filter(kind='remboursement', created__gte=d1).exclude(status__in=('echoue', 'rejete')).aggregate(s=Sum('amount'))['s'] or 0
    if ref > Decimal('1000'):
        found.append(('remboursements', f'{ref} $ de remboursements en 24 h'))
    wd = Payment.objects.filter(purpose='retrait', created__gte=h1)
    if wd.count() > 15 or (wd.aggregate(s=Sum('amount'))['s'] or 0) > Decimal('3000'):
        found.append(('retraits', f'{wd.count()} retraits en 1 h ({wd.aggregate(s=Sum("amount"))["s"] or 0} $)'))
    dep = Payment.objects.filter(kind='depot', created__gte=h1, created__lt=now - timedelta(minutes=10))
    nd, nf = dep.count(), dep.filter(status__in=('echoue', 'rejete')).count()
    if nd >= 6 and nf / nd > 0.6:
        found.append(('depots', f'{nf} paiements sur {nd} échouent depuis 1 h (opérateur en panne ?)'))
    sf = Notice.objects.filter(status='echec', created__gte=h1).count()
    sw = Notice.objects.filter(status='attente', created__lt=now - timedelta(minutes=15)).count()
    if sf > 20 or sw > 50:
        found.append(('sms', f'SMS : {sf} échecs en 1 h, {sw} en attente depuis plus de 15 min'))
    ne = ErrorEvent.objects.filter(last__gte=h1).aggregate(s=Sum('count'))['s'] or 0
    if ne > 30:
        found.append(('erreurs', f'{ne} erreurs techniques en 1 h'))
    bad = sum(1 for e in WalletEntry.objects.filter(created__gte=d1) if e.integrity() == 'bad')
    if bad:
        found.append(('releve', f'{bad} ligne(s) de portefeuille modifiée(s) après coup'))
    sent = []
    for key, txt in found:
        if cache.add(f'alerte:{key}', 1, 6 * 3600):
            alert(txt)
            sent.append(key)
    return ', '.join(t for _k, t in found) or 'aucune anomalie'


def alert(text):
    """Alerte technique : journal d'audit, journal des erreurs et SMS à l'équipe (BNB_ALERT_PHONES)."""
    from django.conf import settings
    from . import notify
    from .models import AuditLog
    AuditLog.objects.create(actor='Supervision', action='Alerte', target='Plateforme', detail=text[:400])
    log.error('Alerte : %s', text)
    for ph in getattr(settings, 'ALERT_PHONES', []):
        notify.send(ph, f'BNB alerte : {text}'[:300], 'alerte')


def livreurs():
    from . import delivery
    return delivery.weekly_payouts()


# (nom, intervalle en secondes, fonction, heure locale minimale pour les tâches quotidiennes)
JOBS = [
    ('heartbeat', 30, heartbeat, None),
    ('sms', 20, sms, None),
    ('paiements', 30, paiements, None),
    ('missions', 30, missions, None),
    ('sequestre', 900, sequestre, None),
    ('anomalies', 900, anomalies, None),
    ('resumes', 3600, resumes, None),
    ('livreurs', 3600, livreurs, None),
    ('sauvegarde', 86400, sauvegarde, 2),
    ('purge', 86400, purge, 3),
]


def _due(job, every, at_hour, now):
    if at_hour is not None:
        loc = timezone.localtime(now)
        last = timezone.localtime(job.last_ok).date() if job.last_ok else None
        return loc.hour >= at_hour and last != loc.date() and (not job.last_run or job.last_run < now - timedelta(minutes=30))
    return not job.last_run or job.last_run + timedelta(seconds=every) <= now


def tick(only=None, force=False):
    """Lance les tâches dues (ou la tâche « only »). Renvoie {nom: résultat ou erreur}."""
    from .models import Job
    from .supervision import record_error
    out = {}
    for name, every, fn, at_hour in JOBS:
        if only and name != only:
            continue
        close_old_connections()
        now = _now()
        job, _ = Job.objects.get_or_create(name=name, defaults={'every': every})
        if not force and not _due(job, every, at_hour, now):
            continue
        took = Job.objects.filter(name=name).filter(Q(running_until__isnull=True) | Q(running_until__lt=now)) \
            .update(running_until=now + timedelta(minutes=30), last_run=now, every=every)
        if not took:
            continue
        try:
            res = fn()
            Job.objects.filter(name=name).update(last_ok=_now(), last_error='', failures=0, runs=F('runs') + 1,
                                                 last_result=str(res or '')[:200], running_until=None)
            out[name] = res
        except Exception as e:  # une tâche en panne n'arrête pas les autres
            import traceback
            close_old_connections()
            Job.objects.filter(name=name).update(last_error=f'{type(e).__name__} : {e}'[:2000], failures=F('failures') + 1,
                                                 runs=F('runs') + 1, running_until=None)
            record_error(f'tâche {name}', f'{type(e).__name__} : {e}', traceback.format_exc()[-6000:])
            log.exception('Tâche %s en échec', name)
            if Job.objects.get(name=name).failures == 3:
                alert(f'la tâche « {name} » échoue depuis 3 passages : {e}'[:250])
            out[name] = e
    return out
