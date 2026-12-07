"""Démonstration des modules de gestion : promotions, caisse clôturée et dépenses, correction de stock, retour avec avoir,
factures normalisées (magasin d'électroménager assujetti à la TVA). La vente à crédit reste désactivée : seul le
super-admin l'active."""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from . import fiscal, retours
from .models import CashSession, Expense, Promo, Sale, Shop, StockAdjust, User, Variant
from .utils import login_key


def load():
    n = {}
    s1 = Shop.objects.filter(pk='s1').first()
    if s1:
        today = timezone.localdate()
        owner = User.objects.filter(username=login_key('+243 81 555 0101')).first()
        p = Promo.objects.create(shop=s1, name='Fête du pagne', kind='pct', value=Decimal('20'), cats=['pagne'], channel='tous',
                                 start=today - timedelta(days=2), end=today + timedelta(days=20))
        Promo.objects.create(shop=s1, name='Bienvenue chez Maison Elamba', kind='pct', value=Decimal('10'), code='BIENVENUE10', channel='tous',
                             start=today - timedelta(days=10), end=today + timedelta(days=60), min_amount=Decimal('30'), uses=3, given=Decimal('14.50'))
        n['promotions'] = Promo.objects.filter(shop=s1).count() if p else 0
        y = timezone.now() - timedelta(days=1)
        s = CashSession.objects.create(shop=s1, opened_at=y.replace(hour=8, minute=5), opened_by='Chantal M.', float_open=Decimal('20'),
                                       closed_at=y.replace(hour=19, minute=10), closed_by='Chantal M.', expected=Decimal('112'),
                                       counted=Decimal('110'), diff=Decimal('-2'), note='Monnaie rendue en trop sur un billet de 20 $',
                                       totals={'tickets': '6', 'especes': '97', 'mobile': '45', 'carte': '0', 'credit': '0', 'cartes': '45',
                                               'avoirs': '0', 'remises': '3', 'total': '142', 'credit_especes': '0', 'credit_mobile': '0',
                                               'depenses_especes': '5', 'depenses_autres': '0', 'retours_especes': '0', 'retours_avoir': '0',
                                               'retours_mobile': '0', 'fond': '20', 'attendu': '112'})
        Expense.objects.create(shop=s1, session=s, cat='transport', label='Taxi-moto, livraison de tissus', amount=Decimal('5'), pay='especes',
                               at=y.replace(hour=11), by='Chantal M.')
        Expense.objects.create(shop=s1, cat='electricite', label='Facture SNEL de novembre', amount=Decimal('38'), pay='mobile',
                               at=y - timedelta(days=4), by='Chantal M.')
        n['clôtures de caisse'] = 1
        v = Variant.objects.filter(product__shop=s1, qty__gt=2).select_related('product').first()
        if v:
            Variant.objects.filter(pk=v.pk).update(qty=v.qty - 1)
            StockAdjust.objects.create(shop=s1, variant=v, name=f'{v.product.name} · {v.label}', delta=-1, reason='casse',
                                       note='Taché pendant l’essayage', value=v.cost or v.product.vprice(v), by='Chantal M.',
                                       at=timezone.now() - timedelta(days=3))
        sale = Sale.objects.filter(shop=s1).prefetch_related('items').order_by('created').first()
        if sale and owner:
            it = sale.items.first()
            if it:
                retours.create(s1, sale, {it.id: (1, True)}, 'Taille ou modèle à échanger', 'avoir', owner, client=sale.client or 'Grâce M.',
                               phone=sale.phone or '+243 81 555 1201')
                n['retours'] = 1
    s12 = Shop.objects.filter(pk='s12').first()
    if s12:
        s12.tva, s12.nif, s12.invoice_mode = True, 'A0000000X (fictif)', 'edef'
        s12.save(update_fields=['tva', 'nif', 'invoice_mode'])
        invs = [fiscal.issue(s12, sale=x) for x in Sale.objects.filter(shop=s12).order_by('created')]
        invs = [i for i in invs if i]
        if invs:
            fiscal.normalize(invs[0], {'def_num': 'DEMO-0001', 'def_code': 'DEF-DEMO-01', 'def_counter': '1/1 FV',
                                       'def_sig': 'DEMO-SANS-VALEUR', 'def_qr': 'Facture de démonstration BNB, sans valeur fiscale'}, None)
        n['factures'] = len(invs)
    return n

