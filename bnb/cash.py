"""Caisse : ouverture avec un fond, dépenses payées en espèces, clôture avec comptage de l'argent et écart expliqué."""
from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from . import constants as C
from . import notify
from .models import CashSession, DebtPayment, Expense, Return, Sale
from .services import BnbError, audit
from .utils import dec, fmt_money, r2

D0 = Decimal('0')


def current(shop):
    return CashSession.objects.filter(shop=shop, closed_at__isnull=True).first()


def open_session(shop, amount, user):
    if current(shop):
        raise BnbError('La caisse est déjà ouverte.')
    amount = r2(dec(amount, 0))
    if amount < 0:
        raise BnbError('Fond de caisse invalide.')
    s = CashSession.objects.create(shop=shop, float_open=amount, opened_by=user.label if user else '')
    audit(user, 'Caisse ouverte', shop.name, f'Fond de caisse {fmt_money(amount)}')
    return s


def add_expense(shop, cat, label, amount, pay, user):
    amount = r2(dec(amount, 0))
    if amount <= 0:
        raise BnbError('Indiquez le montant de la dépense.')
    if not (label or '').strip():
        raise BnbError('Indiquez l’objet de la dépense.')
    cat = cat if cat in dict(C.EXPENSE_CATS) else 'autre'
    pay = pay if pay in dict(C.EXPENSE_PAY) else 'especes'
    s = current(shop)
    if pay == 'especes' and not s:
        raise BnbError('Ouvrez la caisse avant de sortir de l’argent du tiroir.')
    e = Expense.objects.create(shop=shop, session=s if pay == 'especes' else None, cat=cat, label=label.strip()[:200], amount=amount, pay=pay,
                               by=user.label if user else '')
    audit(user, 'Dépense', shop.name, f'{dict(C.EXPENSE_CATS)[cat]} · {label.strip()[:80]} · {fmt_money(amount)}')
    return e


def summary(session, until=None):
    """Totaux de la journée de caisse et argent attendu dans le tiroir."""
    shop = session.shop
    a, b = session.opened_at, until or session.closed_at or timezone.now()
    sales = Sale.objects.filter(shop=shop, created__gte=a, created__lt=b)
    by_pay = defaultdict(lambda: D0)
    n_tickets, disc, avoirs = 0, D0, D0
    for s in sales:
        n_tickets += 1
        by_pay[s.pay] += s.total - s.avoir_amount
        avoirs += s.avoir_amount
        disc += s.discount + s.promo_discount
    dp = defaultdict(lambda: D0)
    for p in DebtPayment.objects.filter(debt__shop=shop, at__gte=a, at__lt=b):
        dp[p.pay] += p.amount
    ex = defaultdict(lambda: D0)
    for e in Expense.objects.filter(shop=shop, at__gte=a, at__lt=b):
        ex[e.pay] += e.amount
    rf = defaultdict(lambda: D0)
    for r in Return.objects.filter(shop=shop, created__gte=a, created__lt=b):
        rf[r.kind] += r.amount
    cash_sales = by_pay['especes']
    expected = r2(session.float_open + cash_sales + dp['especes'] - ex['especes'] - rf['especes'])
    return {
        'tickets': n_tickets, 'especes': cash_sales, 'mobile': by_pay['mobile'], 'carte': by_pay['carte'], 'credit': by_pay['credit'],
        'cartes': by_pay['mobile'] + by_pay['carte'],
        'avoirs': avoirs, 'remises': disc, 'total': sum(by_pay.values(), D0) + avoirs,
        'credit_especes': dp['especes'], 'credit_mobile': dp['mobile'] + dp['carte'],
        'depenses_especes': ex['especes'], 'depenses_autres': ex['mobile'] + ex['banque'],
        'retours_especes': rf['especes'], 'retours_avoir': rf['avoir'] + rf['echange'], 'retours_mobile': rf['mobile'],
        'fond': session.float_open, 'attendu': expected,
    }


def close(session, counted, note, user):
    if not session.is_open:
        raise BnbError('Cette caisse est déjà clôturée.')
    counted = r2(dec(counted, -1))
    if counted < 0:
        raise BnbError('Comptez l’argent du tiroir et saisissez le montant.')
    with transaction.atomic():
        s = CashSession.objects.select_for_update().get(pk=session.pk)
        now = timezone.now()
        t = summary(s, until=now)
        diff = r2(counted - t['attendu'])
        if diff and not (note or '').strip():
            raise BnbError(f'Écart de {fmt_money(diff)} : expliquez-le avant de clôturer (erreur de monnaie, dépense oubliée…).')
        s.closed_at, s.closed_by, s.expected, s.counted, s.diff = now, user.label if user else '', t['attendu'], counted, diff
        s.totals = {k: str(v) for k, v in t.items()}
        s.note = (note or '').strip()[:300]
        s.save()
    audit(user, 'Caisse clôturée', s.shop.name, f'Attendu {fmt_money(s.expected)}, compté {fmt_money(counted)}, écart {fmt_money(diff)}'
          + (f' · {s.note}' if s.note else ''))
    if abs(diff) >= C.CASH_ALERT:
        acct = s.shop.account
        notify.send(acct.phone or s.shop.phone, f'BNB : écart de caisse de {fmt_money(diff)} à {s.shop.name} ({s.closed_by}). '
                                                f'Attendu {fmt_money(s.expected)}, compté {fmt_money(counted)}. Motif : {s.note}'[:400], 'caisse_ecart')
    return s
