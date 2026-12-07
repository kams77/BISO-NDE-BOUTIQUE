"""Ventes à crédit et acomptes. Module désactivé par défaut : seul le super-admin de BNB l'active, pour toutes
les boutiques ou pour celles qu'il choisit (Console > Forfaits et réglages, puis la fiche de la boutique)."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from . import notify
from .models import Debt, DebtPayment
from .services import BnbError, audit, pos_sale
from .utils import dec, fmt_money, phone9, r2


def require(shop):
    if not shop.credit_active():
        raise BnbError('La vente à crédit n’est pas activée pour cet établissement. Elle s’active seulement par BNB.')


def owed(account, phone, exclude=None):
    """Ce que ce client doit encore à l'ensemble des établissements du compte."""
    d = phone9(phone)
    total = 0
    for x in Debt.objects.filter(shop__account=account, status='ouvert', phone__endswith=d[-4:]):
        if phone9(x.phone) == d and x != exclude:
            total += x.left
    return r2(total)


def sell(shop, lines, client, phone, deposit=0, deposit_pay='especes', user=None, serials=None, days=None, promo_code='', note=''):
    """Ticket vendu à crédit, avec un acompte éventuel. Le plafond par client s'applique à tout le compte."""
    require(shop)
    client = (client or '').strip()
    if not client or len(phone9(phone)) < 9:
        raise BnbError('Vente à crédit : indiquez le nom et le téléphone du client.')
    deposit = r2(dec(deposit, 0))
    if deposit < 0:
        raise BnbError('Acompte invalide.')
    if deposit_pay not in ('especes', 'mobile', 'carte'):
        deposit_pay = 'especes'
    with transaction.atomic():
        sale = pos_sale(shop, lines, 'credit', client, phone, False, user, serials=serials, promo_code=promo_code)
        if deposit >= sale.total:
            raise BnbError('L’acompte couvre tout le ticket : encaissez-le normalement.')
        left = sale.total - deposit
        before = owed(shop.account, phone)
        if before + left > shop.credit_limit:
            raise BnbError(f'Plafond de crédit dépassé : {client} doit déjà {fmt_money(before)} ; plafond de {fmt_money(shop.credit_limit)} par client.')
        d = Debt.objects.create(shop=shop, sale=sale, client=client[:160], phone=phone.strip()[:40], amount=sale.total, paid=deposit,
                                due=timezone.localdate() + timedelta(days=days or shop.credit_days), note=(note or '')[:200],
                                created_by=user.label if user else '')
        if deposit:
            DebtPayment.objects.create(debt=d, amount=deposit, pay=deposit_pay, deposit=True, by=user.label if user else '')
    audit(user, 'Vente à crédit', shop.name, f'{client} · {fmt_money(sale.total)}, acompte {fmt_money(deposit)}, à payer avant le {d.due:%d/%m/%Y}')
    notify.send(phone, f'BNB : {shop.name} vous a vendu à crédit pour {fmt_money(sale.total)}. Reste à payer {fmt_money(d.left)} '
                       f'avant le {d.due:%d/%m/%Y}. Merci !', 'credit')
    return sale, d


def pay(debt, amount, pay_='especes', user=None):
    amount = r2(dec(amount, 0))
    if debt.status != 'ouvert':
        raise BnbError('Cette dette est déjà soldée ou annulée.')
    if amount <= 0:
        raise BnbError('Indiquez le montant reçu.')
    if amount > debt.left:
        raise BnbError(f'Le client ne doit plus que {fmt_money(debt.left)}.')
    with transaction.atomic():
        d = Debt.objects.select_for_update().get(pk=debt.pk)
        DebtPayment.objects.create(debt=d, amount=amount, pay=pay_ if pay_ in ('especes', 'mobile', 'carte') else 'especes', by=user.label if user else '')
        d.paid += amount
        if d.left <= 0:
            d.status = 'solde'
        d.save(update_fields=['paid', 'status'])
    audit(user, 'Remboursement de crédit', d.shop.name, f'{d.client} · {fmt_money(amount)} reçu, reste {fmt_money(d.left)}')
    return d


def remind(debt, user=None):
    if debt.status != 'ouvert':
        raise BnbError('Rien à rappeler : la dette est soldée.')
    if debt.reminded_at and timezone.now() - debt.reminded_at < timedelta(hours=20):
        raise BnbError('Un rappel est déjà parti aujourd’hui.')
    late = ' (échéance dépassée)' if debt.late else ''
    notify.send(debt.phone, f'BNB : rappel de {debt.shop.name}. Il reste {fmt_money(debt.left)} à payer sur votre achat à crédit du '
                            f'{timezone.localtime(debt.created):%d/%m/%Y}, à régler avant le {debt.due:%d/%m/%Y}{late}.', 'credit_rappel')
    debt.reminded_at = timezone.now()
    debt.save(update_fields=['reminded_at'])
    audit(user, 'Rappel de crédit envoyé', debt.shop.name, f'{debt.client} · {fmt_money(debt.left)}')


def cancel(debt, user, note):
    if user.role not in ('proprietaire', 'gerant'):
        raise BnbError('Seuls le propriétaire et le gérant annulent une dette.')
    if not (note or '').strip():
        raise BnbError('Indiquez pourquoi la dette est annulée.')
    debt.status, debt.note = 'annule', note.strip()[:200]
    debt.save(update_fields=['status', 'note'])
    audit(user, 'Dette annulée', debt.shop.name, f'{debt.client} · {fmt_money(debt.left)} · {note}')
