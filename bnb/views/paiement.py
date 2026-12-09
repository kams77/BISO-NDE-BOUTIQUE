"""Paiements pawaPay : rappels de pawaPay et état d'un paiement en attente (page « Merci »)."""
import json
import logging

from django.http import Http404, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .. import payments
from .. import pawapay as P
from ..models import Payment

log = logging.getLogger('bnb.pawapay')
KINDS = {'depot': 'depot', 'versement': 'versement', 'remboursement': 'remboursement'}


@csrf_exempt
@require_POST
def callback(request, kind):
    """Rappel de pawaPay. Le contenu n'est jamais cru : BNB relit l'état de l'opération auprès de l'API pawaPay."""
    if kind not in KINDS:
        raise Http404
    try:
        d = json.loads(request.body or b'{}')
    except ValueError:
        return JsonResponse({'error': 'bad_request'}, status=400)
    pid = str(d.get(P.ID_FIELD[kind]) or '')[:36]
    p = Payment.objects.filter(pk=pid, kind=kind).first()
    if not p:
        log.warning('Rappel pawaPay inconnu : %s %s', kind, pid)
        return JsonResponse({'ok': True, 'known': False})
    payments.refresh(p, force=True)
    return JsonResponse({'ok': True})


def status(request, pid):
    """État d'un paiement lancé depuis ce navigateur (commande ou rechargement), demandé par la page toutes les 4 s."""
    if pid not in (request.session.get('payments') or []):
        raise Http404
    p = Payment.objects.filter(pk=pid).first()
    if not p:
        raise Http404
    p = payments.refresh(p)
    return JsonResponse({'status': p.status, 'label': p.get_status_display(), 'done': not p.is_open, 'ok': p.status == 'reussi',
                         'failure': p.failure if p.status in ('echoue', 'rejete') else ''})
