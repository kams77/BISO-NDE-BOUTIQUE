"""Client de l'API pawaPay v2 : paiements Mobile Money réels en RDC (M-Pesa, Orange Money, Airtel Money).

BNB a un compte marchand pawaPay. Les clients paient sur ce compte (dépôts) ; BNB verse ensuite l'argent dû aux
boutiques et aux livreurs (versements) et rembourse les clients (remboursements). Il n'y a pas de mode simulé :
sans jeton pawaPay, toute opération Mobile Money est refusée avec un message clair.

Réglages (fichier .env) :
  BNB_PAWAPAY_TOKEN   jeton d'API créé dans le tableau de bord pawaPay (Settings → API tokens)
  BNB_PAWAPAY_ENV     sandbox (bac à sable pawaPay) ou production

Rappels (callbacks) à déclarer dans le tableau de bord pawaPay :
  dépôts            https://<domaine>/api/pawapay/depot/
  versements        https://<domaine>/api/pawapay/versement/
  remboursements    https://<domaine>/api/pawapay/remboursement/
Un rappel n'est jamais cru sur parole : BNB relit l'état de l'opération auprès de l'API avant d'agir (voir payments.py).

Documentation : https://docs.pawapay.io/v2/api-reference
"""
import json
import logging
import re
import urllib.error
import urllib.request
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache

from .errors import BnbError
from .utils import digits

log = logging.getLogger('bnb.pawapay')

# Opérateurs proposés aux clients → codes fournisseur pawaPay en RDC (pays COD)
PROVIDERS = {'M-Pesa': 'VODACOM_MPESA_COD', 'Orange Money': 'ORANGE_COD', 'Airtel Money': 'AIRTEL_COD'}
OPERATOR_OF = {v: k for k, v in PROVIDERS.items()}
CURRENCY = 'USD'
COUNTRY = 'COD'
PATHS = {'depot': '/v2/deposits', 'versement': '/v2/payouts', 'remboursement': '/v2/refunds'}
ID_FIELD = {'depot': 'depositId', 'versement': 'payoutId', 'remboursement': 'refundId'}

# Raisons d'échec renvoyées par pawaPay, en mots simples pour le client ou la boutique
REASONS = {
    'PAYMENT_NOT_APPROVED': 'le paiement n’a pas été validé sur le téléphone (code PIN)',
    'INSUFFICIENT_BALANCE': 'le solde Mobile Money est insuffisant',
    'INVALID_PHONE_NUMBER': 'le numéro Mobile Money n’est pas valide',
    'INVALID_PROVIDER': 'ce numéro n’appartient pas à l’opérateur choisi',
    'PROVIDER_TEMPORARILY_UNAVAILABLE': 'l’opérateur Mobile Money est momentanément indisponible',
    'AMOUNT_OUT_OF_BOUNDS': 'le montant dépasse les limites de l’opérateur',
    'INVALID_AMOUNT': 'le montant n’est pas accepté par l’opérateur',
    'INVALID_CURRENCY': 'la devise n’est pas acceptée par l’opérateur',
    'DEPOSITS_NOT_ALLOWED': 'les encaissements ne sont pas ouverts sur le compte pawaPay de BNB',
    'PAYOUTS_NOT_ALLOWED': 'les versements ne sont pas ouverts sur le compte pawaPay de BNB',
    'REFUNDS_NOT_ALLOWED': 'les remboursements ne sont pas ouverts sur le compte pawaPay de BNB',
    'WALLET_LIMIT_REACHED': 'le compte Mobile Money a atteint sa limite',
    'RECIPIENT_NOT_FOUND': 'le numéro Mobile Money du bénéficiaire est introuvable',
    'MANUALLY_CANCELLED': 'l’opération a été annulée',
    'PAYER_NOT_FOUND': 'le numéro Mobile Money est introuvable',
    'PAYER_LIMIT_REACHED': 'le compte Mobile Money a atteint sa limite',
    'UNSPECIFIED_FAILURE': 'l’opérateur a refusé l’opération',
    'UNKNOWN_ERROR': 'erreur inconnue chez pawaPay',
    'AUTHENTICATION_ERROR': 'le jeton pawaPay de BNB est refusé',
    'NO_AUTHENTICATION': 'le jeton pawaPay de BNB est absent',
    'AUTHORISATION_ERROR': 'le compte pawaPay de BNB n’a pas ce droit',
}


class PawaPayError(BnbError):
    """Refus lisible (configuration absente, numéro invalide…)."""


class Unreachable(Exception):
    """pawaPay n'a pas répondu (réseau, délai, erreur 5xx) : l'état réel doit être vérifié plus tard."""


def configured():
    return bool(getattr(settings, 'PAWAPAY_TOKEN', ''))


def base_url():
    return 'https://api.pawapay.io' if getattr(settings, 'PAWAPAY_ENV', 'sandbox') == 'production' else 'https://api.sandbox.pawapay.io'


def reason(code, message=''):
    txt = REASONS.get(code or '')
    return txt or (message or code or 'refus de l’opérateur')


def provider_for(operator):
    return PROVIDERS.get(operator, operator if operator in OPERATOR_OF else '')


def msisdn(phone):
    """Numéro au format pawaPay : 243 suivi de 9 chiffres, sans « + » ni zéro."""
    d = digits(phone)
    if d.startswith('00'):
        d = d[2:]
    if len(d) == 10 and d.startswith('0'):
        d = '243' + d[1:]
    elif len(d) == 9:
        d = '243' + d
    if not (len(d) == 12 and d.startswith('243') and d[3] != '0'):
        raise PawaPayError('Numéro Mobile Money invalide : indiquez un numéro congolais (ex. 081 234 56 78).')
    return d


def amount_str(v):
    """Montant au format pawaPay : jusqu'à 2 décimales, sans zéro final (« 15 », « 15.5 », « 15.25 »)."""
    q = Decimal(v).quantize(Decimal('0.01'))
    if q <= 0:
        raise PawaPayError('Montant invalide.')
    s = format(q.normalize(), 'f')
    return s


def customer_message(text):
    """Texte affiché sur le relevé du client : 4 à 22 caractères, lettres, chiffres et espaces."""
    t = re.sub(r'[^A-Za-z0-9 ]+', ' ', text or '')
    t = re.sub(r'\s+', ' ', t).strip()[:22].strip()
    return t if len(t) >= 4 else 'BNB Kinshasa'


def _request(method, path, body=None):
    """Appel HTTP à pawaPay : (code HTTP, réponse JSON). Lève Unreachable si pawaPay ne répond pas."""
    if not configured():
        raise PawaPayError('Paiement Mobile Money indisponible : le compte pawaPay de BNB n’est pas encore configuré.')
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base_url() + path, data=data, method=method, headers={
        'Authorization': 'Bearer ' + settings.PAWAPAY_TOKEN, 'Content-Type': 'application/json', 'Accept': 'application/json',
        'User-Agent': 'BNB-Kinshasa/1.0'})
    try:
        with urllib.request.urlopen(req, timeout=getattr(settings, 'PAWAPAY_TIMEOUT', 25)) as r:
            raw = r.read()
            return r.status, json.loads(raw or b'{}')
    except urllib.error.HTTPError as e:
        try:
            j = json.loads(e.read() or b'{}')
        except ValueError:
            j = {}
        if e.code >= 500:
            raise Unreachable(f'pawaPay : erreur {e.code}') from e
        return e.code, j
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise Unreachable(f'pawaPay injoignable : {e}') from e


def initiate(kind, body):
    """Lance un dépôt, un versement ou un remboursement. Renvoie (statut, code d'échec, message d'échec).

    statut : ACCEPTED, REJECTED, DUPLICATE_IGNORED (ou ENQUEUED pour un versement)."""
    code, j = _request('POST', PATHS[kind], body)
    st = j.get('status') or ('REJECTED' if code >= 400 else '')
    fr = j.get('failureReason') or {}
    if code >= 400 and st not in ('REJECTED',):
        st = 'REJECTED'
    log.info('pawaPay %s %s : %s %s', kind, body.get(ID_FIELD[kind]), st, fr.get('failureCode', ''))
    return st, fr.get('failureCode', ''), fr.get('failureMessage', '')


def fetch(kind, pid):
    """État d'une opération chez pawaPay : dictionnaire « data », ou None si pawaPay ne la connaît pas (NOT_FOUND)."""
    code, j = _request('GET', f'{PATHS[kind]}/{pid}')
    if code >= 400:
        fr = j.get('failureReason') or {}
        raise PawaPayError(reason(fr.get('failureCode'), fr.get('failureMessage')))
    if j.get('status') == 'NOT_FOUND':
        return None
    if j.get('status') != 'FOUND' or not isinstance(j.get('data'), dict):
        raise Unreachable('Réponse pawaPay inattendue.')
    return j['data']


def deposit_body(pid, amount, phone, provider, message, client_ref='', metadata=None):
    return {'depositId': pid, 'payer': {'type': 'MMO', 'accountDetails': {'phoneNumber': phone, 'provider': provider}},
            'amount': amount_str(amount), 'currency': CURRENCY, 'customerMessage': customer_message(message),
            **({'clientReferenceId': client_ref[:60]} if client_ref else {}), **({'metadata': metadata} if metadata else {})}


def payout_body(pid, amount, phone, provider, message, client_ref='', metadata=None):
    return {'payoutId': pid, 'recipient': {'type': 'MMO', 'accountDetails': {'phoneNumber': phone, 'provider': provider}},
            'amount': amount_str(amount), 'currency': CURRENCY, 'customerMessage': customer_message(message),
            **({'clientReferenceId': client_ref[:60]} if client_ref else {}), **({'metadata': metadata} if metadata else {})}


def refund_body(pid, deposit_id, amount, client_ref='', metadata=None):
    return {'refundId': pid, 'depositId': deposit_id, 'amount': amount_str(amount), 'currency': CURRENCY,
            **({'clientReferenceId': client_ref[:60]} if client_ref else {}), **({'metadata': metadata} if metadata else {})}


def predict_provider(phone):
    """Opérateur réel d'un numéro (portabilité comprise) selon pawaPay ; '' si l'API ne sait pas."""
    try:
        code, j = _request('POST', '/v2/predict-provider', {'phoneNumber': phone})
    except (Unreachable, PawaPayError):
        return ''
    return j.get('provider', '') if code == 200 and j.get('country') == COUNTRY else ''


def active_conf(operation='DEPOSIT'):
    """Fournisseurs ouverts sur le compte pawaPay de BNB en RDC (gardé 10 minutes) : {provider: {status, min, max}}."""
    key = f'pawapay-conf:{operation}'
    out = cache.get(key)
    if out is not None:
        return out
    out = {}
    try:
        code, j = _request('GET', f'/v2/active-conf?country={COUNTRY}&operationType={operation}')
    except (Unreachable, PawaPayError):
        return {}
    if code == 200:
        for c in j.get('countries') or []:
            if c.get('country') != COUNTRY:
                continue
            for p in c.get('providers') or []:
                for cur in p.get('currencies') or []:
                    if cur.get('currency') != CURRENCY:
                        continue
                    op = (cur.get('operationTypes') or {}).get(operation) or {}
                    out[p.get('provider')] = {
                        'status': op.get('status', ''),
                        'min': op.get('minAmount') or op.get('minTransactionLimit'),
                        'max': op.get('maxAmount') or op.get('maxTransactionLimit'),
                        'name': p.get('displayName') or OPERATOR_OF.get(p.get('provider'), p.get('provider')),
                    }
        cache.set(key, out, 600)
    return out
