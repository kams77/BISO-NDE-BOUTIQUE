"""Doublure de l'API pawaPay et des fournisseurs SMS pour les tests (jamais utilisée par le site lui-même)."""
from bnb import pawapay as P


class FakePawaPay:
    """Répond comme l'API pawaPay v2 : opérations acceptées, puis état final « final » (COMPLETED par défaut)."""

    def __init__(self):
        self.ops, self.calls = {}, []
        self.final, self.reject, self.down, self.provider = 'COMPLETED', '', False, 'VODACOM_MPESA_COD'

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if self.down:
            raise P.Unreachable('pawaPay injoignable (test)')
        if path == '/v2/predict-provider':
            return 200, {'country': 'COD', 'provider': self.provider, 'phoneNumber': body['phoneNumber']}
        if path.startswith('/v2/active-conf'):
            return 200, {'countries': [{'country': 'COD', 'providers': [{'provider': p, 'displayName': n, 'currencies': [
                {'currency': 'USD', 'operationTypes': {'DEPOSIT': {'status': 'OPERATIONAL', 'minAmount': '1', 'maxAmount': '2000'}}}]}
                for n, p in P.PROVIDERS.items()]}]}
        kind = next(k for k, pa in P.PATHS.items() if path.startswith(pa))
        idf = P.ID_FIELD[kind]
        if method == 'POST':
            pid = body[idf]
            if self.reject:
                return 200, {idf: pid, 'status': 'REJECTED', 'failureReason': {'failureCode': self.reject, 'failureMessage': 'refus'}}
            if pid in self.ops:
                return 200, {idf: pid, 'status': 'DUPLICATE_IGNORED'}
            self.ops[pid] = dict(body, kind=kind)
            return 200, {idf: pid, 'status': 'ACCEPTED', 'created': '2026-12-01T10:00:00Z'}
        pid = path.rsplit('/', 1)[1]
        op = self.ops.get(pid)
        if not op:
            return 200, {'status': 'NOT_FOUND', 'data': []}
        data = {idf: pid, 'status': self.final, 'amount': op['amount'], 'currency': 'USD', 'country': 'COD',
                'providerTransactionId': 'PT-' + pid[:8]}
        if self.final == 'FAILED':
            data['failureReason'] = {'failureCode': 'INSUFFICIENT_BALANCE', 'failureMessage': 'solde insuffisant'}
        return 200, {'status': 'FOUND', 'data': data}

    def of(self, kind):
        return [o for o in self.ops.values() if o['kind'] == kind]


class SmsBox:
    """Fournisseur SMS de test : garde les messages au lieu de les envoyer."""

    def __init__(self):
        self.sent = []

    def __call__(self, channel, provider, to, text):
        self.sent.append((to, text))
        return f'TEST-{len(self.sent)}'

    def last(self, to=None):
        from bnb.utils import phone9
        for t, x in reversed(self.sent):
            if to is None or phone9(t) == phone9(to):
                return x
        return ''

    def code(self, to=None):
        import re
        t = self.last(to)
        m = re.search(r'(?<![\w-])(\d{4,6})(?!\d)', t)  # le code est le seul nombre isolé de 4 à 6 chiffres du message
        return m.group(1) if m else ''
