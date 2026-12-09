"""Supervision : journal des erreurs en base (visible dans la Console), état de santé du service et alertes.

- DbErrorHandler : chaque erreur (page en erreur 500, paiement ou tâche en échec) est notée dans ErrorEvent ; les
  erreurs identiques sont regroupées (compteur) pour ne pas remplir la base.
- health() : base de données, planificateur, file des SMS et paiements en attente, pour /api/sante/ et la Console.
- Sentry facultatif : BNB_SENTRY_DSN (et le paquet sentry-sdk) envoie aussi les erreurs à Sentry.
"""
import hashlib
import logging
import traceback
from datetime import timedelta

from django.utils import timezone

_busy = False


class DbErrorHandler(logging.Handler):
    def emit(self, record):
        global _busy
        if _busy:  # une erreur pendant l'écriture du journal ne doit pas boucler
            return
        _busy = True
        try:
            record_error(record.name, record.getMessage(), _detail(record), getattr(getattr(record, 'request', None), 'path', ''))
        except Exception:
            pass
        finally:
            _busy = False


def _detail(record):
    if record.exc_info:
        return ''.join(traceback.format_exception(*record.exc_info))[-6000:]
    return ''


def record_error(source, message, detail='', path=''):
    from django.db import connection
    from .models import ErrorEvent
    if connection.in_atomic_block and connection.needs_rollback:
        return None
    msg = (message or '')[:500]
    fp = hashlib.sha256(f'{source}|{msg[:200]}|{path}'.encode()).hexdigest()
    now = timezone.now()
    e = ErrorEvent.objects.filter(fingerprint=fp, last__gte=now - timedelta(days=1)).first()
    if e:
        ErrorEvent.objects.filter(pk=e.pk).update(count=e.count + 1, last=now, detail=detail or e.detail)
        return e
    return ErrorEvent.objects.create(source=source[:80], message=msg, detail=detail, path=(path or '')[:300], fingerprint=fp, last=now)


def health():
    """État du service. ok=False si la base ne répond pas ou si le planificateur est arrêté depuis plus de 5 minutes."""
    from django.db import connection
    out = {'db': False, 'worker': None, 'ok': False}
    try:
        with connection.cursor() as c:
            c.execute('SELECT 1')
        out['db'] = True
    except Exception as e:  # la base ne répond pas
        out['db_error'] = str(e)[:200]
        return out
    from . import notify, pawapay
    from .models import ErrorEvent, Job, Notice, Payment
    now = timezone.now()
    beat = Job.objects.filter(name='heartbeat').values_list('last_ok', flat=True).first()
    out['worker'] = round((now - beat).total_seconds()) if beat else None
    out['sms_waiting'] = Notice.objects.filter(status='attente').count()
    out['sms_failed_24h'] = Notice.objects.filter(status='echec', created__gte=now - timedelta(days=1)).count()
    out['payments_open'] = Payment.objects.filter(status__in=('cree', 'accepte', 'en_cours')).count()
    out['errors_24h'] = ErrorEvent.objects.filter(last__gte=now - timedelta(days=1)).count()
    out['jobs_failing'] = list(Job.objects.filter(failures__gt=0).exclude(last_error='').values_list('name', flat=True))
    out['sms'] = notify.configured()
    out['pawapay'] = pawapay.configured()
    out['ok'] = out['db'] and out['worker'] is not None and out['worker'] < 300
    return out
