"""Petites fonctions communes : téléphones, montants, dates."""
import re
from decimal import ROUND_HALF_UP, Decimal

from django.utils import timezone

D0 = Decimal('0')


def digits(s):
    return re.sub(r'\D+', '', str(s or ''))


def login_key(s):
    """Identifiant de connexion : téléphone (243 + 9 chiffres) ou e-mail en minuscules."""
    s = str(s or '').strip().lower()
    if '@' in s:
        return s
    d = digits(s)
    if len(d) == 10 and d[0] == '0':
        d = '243' + d[1:]
    if len(d) == 9:
        d = '243' + d
    return d


def phone9(s):
    return digits(s)[-9:]


def dec(v, default=D0):
    try:
        if v is None or str(v).strip() == '':
            return default
        return Decimal(str(v).replace(',', '.').replace(' ', '')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    except Exception:
        return default


def to_int(v, default=0):
    try:
        return int(float(str(v).replace(',', '.')))
    except Exception:
        return default


def r2(v):
    return Decimal(v).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def fmt_money(v):
    """$1 234,50 (le dollar devant, à la congolaise)."""
    v = Decimal(v or 0)
    neg = v < 0
    v = abs(v).quantize(Decimal('0.01'))
    whole, frac = divmod(v, 1)
    s = f'{int(whole):,}'.replace(',', ' ')
    if frac:
        s += ',' + f'{frac:.2f}'[2:]
    return ('−' if neg else '') + '$' + s


def fmt_fc(v, rate):
    n = int((Decimal(v or 0) * rate).quantize(Decimal('1')))
    return f'{n:,}'.replace(',', ' ') + ' FC'


def plural(n, word, pl=None):
    return f'{n} {pl or word + "s"}' if abs(n) > 1 else f'{n} {word}'


MOIS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.']


def fdate(dt):
    if not dt:
        return '—'
    dt = timezone.localtime(dt)
    return f'{dt.day} {MOIS[dt.month - 1]} {dt.year}' if dt.year != timezone.localtime().year else f'{dt.day} {MOIS[dt.month - 1]}'


def fdt(dt):
    if not dt:
        return '—'
    d = timezone.localtime(dt)
    return f'{fdate(dt)}, {d.hour:02d}:{d.minute:02d}'


def norm(s):
    import unicodedata
    s = unicodedata.normalize('NFD', str(s or '').lower())
    return ''.join(c for c in s if unicodedata.category(c) != 'Mn')
