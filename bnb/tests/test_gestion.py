"""Modules de gestion : vente à crédit (désactivée par défaut), clôture de caisse, inventaire, retours et avoirs,
promotions et codes promo, factures normalisées, caisse sans connexion, comptes clients, double vérification."""
import json
from decimal import Decimal
from unittest import mock

from django.core.management import call_command
from django.test import override_settings

from bnb import security
from bnb import services as S
from bnb.models import (CashSession, Customer, Debt, Invoice, Notice, Order, PlatformConfig, Product, Promo, Sale, Shop, StockAdjust,
                        StockCount, StoreCredit, User, UserDevice, Variant)

from .test_bnb import PW, BnbTestCase

SUPER, FIN, OWNER = '+243 81 555 0900', '+243 81 555 0901', '+243 81 555 0101'


class CaisseMixin:
    def ticket(self, *vids):
        for v in vids:
            self.client.post('/boutique/caisse/', {'act': 'add', 'v': v})

    def stock_variant(self, shop='s1', n=3, serial=False):
        return Variant.objects.filter(product__shop_id=shop, qty__gte=n, product__serial_tracked=serial).select_related('product').first()


class CreditTests(CaisseMixin, BnbTestCase):
    def test_desactive_par_defaut_et_active_par_le_super_admin(self):
        self.owner()
        self.assertEqual(PlatformConfig.get().credit_mode, 'off')
        self.assertRedirects(self.client.get('/boutique/credits/'), '/boutique/tableau/', fetch_redirect_response=False)
        self.assertNotContains(self.ok('/boutique/caisse/'), 'Crédit (à payer plus tard)')
        v = self.stock_variant()
        with self.assertRaises(S.BnbError):
            S.pos_sale(Shop.objects.get(pk='s1'), [(v.id, 1)], 'credit', 'Test', '+243 81 000 0001')
        # la finance ne peut pas activer (module réservé au super-admin)
        self.client.force_login(self.user(FIN))
        self.client.post('/console/reglages/', {'act': 'credit', 'credit_mode': 'toutes'})
        self.assertEqual(PlatformConfig.get().credit_mode, 'off')
        self.client.force_login(self.user(SUPER))
        self.client.post('/console/reglages/', {'act': 'credit', 'credit_mode': 'choisies'})
        self.client.post('/console/boutiques/', {'act': 'credit_on', 'id': 's1'})
        self.assertTrue(Shop.objects.get(pk='s1').credit_on)
        self.assertFalse(Shop.objects.get(pk='s3').credit_active())

    def test_vente_a_credit_acompte_plafond_et_remboursement(self):
        cfg = PlatformConfig.get()
        cfg.credit_mode = 'toutes'
        cfg.save()
        self.owner()
        v = self.stock_variant()
        self.ticket(v.id)
        r = self.client.post('/boutique/caisse/', {'act': 'pay', 'pay': 'credit', 'client': 'Mama Nzeba', 'cphone': '+243 81 777 4444',
                                                    'deposit': '5', 'deposit_pay': 'especes'})
        sale = Sale.objects.filter(pay='credit').latest('created')
        self.assertRedirects(r, f'/boutique/ticket/{sale.id}/', fetch_redirect_response=False)
        d = Debt.objects.get(sale=sale)
        self.assertEqual((d.amount, d.paid, d.status), (sale.total, Decimal('5'), 'ouvert'))
        self.assertTrue(Notice.objects.filter(event='credit', to='+243817774444').exists())
        self.assertContains(self.ok(f'/boutique/ticket/{sale.id}/'), 'Vente à crédit')
        # plafond par client
        s1 = Shop.objects.get(pk='s1')
        s1.credit_limit = d.left + 1
        s1.save()
        with self.assertRaises(S.BnbError):
            from bnb import credit
            credit.sell(s1, [(v.id, 1)], 'Mama Nzeba', '+243 81 777 4444', 0, user=self.user(OWNER))
        self.assertContains(self.ok('/boutique/credits/'), 'Mama Nzeba')
        self.client.post('/boutique/credits/', {'act': 'remind', 'id': d.id})
        self.assertTrue(Notice.objects.filter(event='credit_rappel').exists())
        self.client.post('/boutique/credits/', {'act': 'pay', 'id': d.id, 'amount': str(d.left), 'pay': 'mobile'})
        d.refresh_from_db()
        self.assertEqual(d.status, 'solde')


class CaisseClotureTests(CaisseMixin, BnbTestCase):
    def test_ouverture_depense_cloture_et_ecart(self):
        self.owner()
        self.assertContains(self.ok('/boutique/caisse/'), 'Caisse pas encore ouverte')
        self.client.post('/boutique/cloture/', {'act': 'open', 'float': '20'})
        v = self.stock_variant()
        self.ticket(v.id)
        self.client.post('/boutique/caisse/', {'act': 'pay', 'pay': 'especes'})
        sale = Sale.objects.filter(shop_id='s1').latest('created')
        self.client.post('/boutique/cloture/', {'act': 'expense', 'cat': 'transport', 'label': 'Taxi', 'amount': '3', 'pay': 'especes'})
        s = CashSession.objects.get(shop_id='s1', closed_at__isnull=True)
        from bnb import cash
        expected = Decimal('20') + sale.total - 3
        self.assertEqual(cash.summary(s)['attendu'], expected)
        self.client.post('/boutique/cloture/', {'act': 'close', 'counted': str(expected - 10)})  # écart sans explication : refusé
        s.refresh_from_db()
        self.assertIsNone(s.closed_at)
        r = self.client.post('/boutique/cloture/', {'act': 'close', 'counted': str(expected - 10), 'note': 'Billet manquant'})
        s.refresh_from_db()
        self.assertEqual(s.diff, Decimal('-10'))
        self.assertRedirects(r, f'/boutique/cloture/?z={s.id}', fetch_redirect_response=False)
        self.assertContains(self.ok(f'/boutique/cloture/?z={s.id}'), 'Rapport de caisse')
        self.assertTrue(Notice.objects.filter(event='caisse_ecart').exists())


class StockRetoursTests(CaisseMixin, BnbTestCase):
    def test_correction_et_inventaire(self):
        self.owner()
        v = self.stock_variant(n=4)
        q0 = v.qty
        self.client.post('/boutique/inventaire/', {'act': 'adjust', 'v': v.id, 'delta': '2', 'reason': 'casse', 'note': 'Tombé'})
        v.refresh_from_db()
        self.assertEqual(v.qty, q0 - 2)  # une casse retire toujours
        self.assertTrue(StockAdjust.objects.filter(variant=v, delta=-2, reason='casse').exists())
        self.client.post('/boutique/inventaire/', {'act': 'start', 'cat': v.product.cat})
        c = StockCount.objects.get(shop_id='s1', status='en_cours')
        data = {'act': 'validate', 'id': c.id}
        for line in c.lines.all():
            data[f'c_{line.id}'] = str(line.expected - (1 if line.variant_id == v.id else 0))
        S.pos_sale(Shop.objects.get(pk='s1'), [(v.id, 1)], 'especes')  # vente pendant le comptage
        self.client.post('/boutique/inventaire/', data)
        c.refresh_from_db()
        v.refresh_from_db()
        self.assertEqual(c.status, 'valide')
        self.assertEqual(v.qty, q0 - 2 - 1 - 1)  # casse, vente gardée, écart d'inventaire

    def test_retour_avec_avoir_puis_avoir_utilise_en_caisse(self):
        self.owner()
        v = self.stock_variant(n=3)
        s1 = Shop.objects.get(pk='s1')
        sale = S.pos_sale(s1, [(v.id, 2)], 'especes', 'Client Retour', '')
        q = Variant.objects.get(pk=v.id).qty
        it = sale.items.first()
        self.client.post('/boutique/retours/', {'t': sale.id[-6:].upper(), f'q_{it.id}': '1', f'r_{it.id}': '1', 'reason': 'Article défectueux',
                                                'kind': 'avoir', 'phone': '+243 81 777 5555'})
        ac = StoreCredit.objects.get(shop=s1, phone='+243 81 777 5555')
        self.assertEqual(ac.balance, it.unit_price)
        self.assertEqual(Variant.objects.get(pk=v.id).qty, q + 1)
        self.assertTrue(Notice.objects.filter(event='avoir').exists())
        with self.assertRaises(S.BnbError):  # on ne rend pas plus que vendu
            from bnb import retours
            retours.create(s1, sale, {it.id: (2, True)}, 'Autre', 'especes', self.user(OWNER))
        sale2 = S.pos_sale(s1, [(v.id, 2)], 'especes', avoir_code=ac.code.lower())
        ac.refresh_from_db()
        self.assertEqual(sale2.avoir_amount, it.unit_price)
        self.assertEqual(ac.balance, 0)


class PromoTests(CaisseMixin, BnbTestCase):
    def test_promotion_automatique_et_code_promo(self):
        p = Product.objects.get(pk='p02')
        v = p.variants.filter(qty__gte=2).first()
        base = p.unit_price(v, 1)
        self.owner()
        self.client.post('/boutique/promos/', {'act': 'save', 'name': 'Soldes chemises', 'kind': 'pct', 'value': '25', 'channel': 'tous',
                                               'start': '2020-01-01', 'end': '2099-12-31', 'products': [p.id]})
        promo = Promo.objects.get(name='Soldes chemises')
        self.assertContains(self.client_class().get('/a/p02/'), '−25 %')
        c = self.client_class()
        c.post('/panier/', {'act': 'add', 'v': v.id, 'q': 2})
        c.post('/commande/', {'name': 'Client Promo', 'phone': '+243 81 777 6666', 'commune': 'Gombe', 'addr': 'Av. 1', 'pay': 'livraison',
                              'promo': 'bienvenue10'})
        o = Order.objects.get(customer_phone='+243 81 777 6666')
        self.assertEqual(o.items.first().unit_price, (base * Decimal('0.75')).quantize(Decimal('0.01')))
        self.assertEqual(o.promo_code, 'BIENVENUE10')
        self.assertEqual(o.discount, (o.items.first().unit_price * 2 * Decimal('0.10')).quantize(Decimal('0.01')))
        self.assertEqual(o.total, o.items.first().unit_price * 2 - o.discount)
        promo.refresh_from_db()
        self.assertEqual(promo.uses, 1)
        c.post('/panier/', {'act': 'add', 'v': v.id, 'q': 1})
        r = c.post('/commande/', {'name': 'Client Promo', 'phone': '+243 81 777 6667', 'commune': 'Gombe', 'addr': 'Av. 1', 'pay': 'livraison',
                                  'promo': 'FAUX'})
        self.assertContains(r, 'inconnu')
        self.assertFalse(Order.objects.filter(customer_phone='+243 81 777 6667').exists())


class FacturesTests(CaisseMixin, BnbTestCase):
    def test_factures_normalisees(self):
        s12 = Shop.objects.get(pk='s12')
        self.assertGreater(Invoice.objects.filter(shop=s12).count(), 0)
        self.client.force_login(self.user('+243 97 555 0808'))
        self.client.post('/boutique/etablissement/', {'shop': 's12'})
        inv = Invoice.objects.filter(shop=s12, status='a_normaliser').first()
        self.assertEqual(inv.total_ht + inv.tva, inv.total_ttc)
        self.client.post('/boutique/factures/', {'act': 'normalize', 'id': inv.id, 'def_num': 'FN-0042', 'def_code': 'UF-12', 'def_qr': 'https://exemple/verif'})
        inv.refresh_from_db()
        self.assertEqual(inv.status, 'normalisee')
        r = self.ok(f'/boutique/factures/?imprimer={inv.id}')
        self.assertContains(r, 'Facture normalisée')
        self.assertContains(r, '<svg')
        v = Variant.objects.filter(product__shop=s12, qty__gte=1, product__serial_tracked=False).first()
        sale = S.pos_sale(s12, [(v.id, 1)], 'especes')
        self.assertTrue(Invoice.objects.filter(sale=sale).exists())


class SansConnexionTests(CaisseMixin, BnbTestCase):
    def test_ventes_envoyees_au_retour_du_reseau(self):
        self.owner()
        v = self.stock_variant(n=1)
        body = {'sales': [{'uid': 'off-abc123', 'at': '2026-12-07T09:30:00Z', 'lines': [[v.id, v.qty + 2]], 'pay': 'especes', 'client': 'Hors ligne'}]}
        r = self.client.post('/boutique/caisse/sync/', json.dumps(body), content_type='application/json')
        res = r.json()['results'][0]
        self.assertTrue(res['ok'], res)
        self.assertEqual(Variant.objects.get(pk=v.id).qty, -2)  # vente réelle : le stock passe sous zéro et se voit
        r = self.client.post('/boutique/caisse/sync/', json.dumps(body), content_type='application/json')  # envoyée deux fois
        self.assertTrue(r.json()['results'][0]['ok'])
        self.assertEqual(Sale.objects.filter(offline_uid='off-abc123').count(), 1)
        bad = {'sales': [{'uid': 'pas-bon', 'lines': [[v.id, 1]]}]}
        self.assertFalse(self.client.post('/boutique/caisse/sync/', json.dumps(bad), content_type='application/json').json()['results'][0]['ok'])


class CompteClientTests(BnbTestCase):
    def test_sans_fournisseur_sms_pas_de_compte(self):
        self.assertContains(self.ok('/compte/'), 'dès que l’envoi de SMS ou WhatsApp est branché')

    @override_settings(SMS_PROVIDER='twilio')
    def test_connexion_par_code_historique_et_donnees(self):
        sent = {}

        def fake_send(phone, text, event=''):
            sent['text'] = text
        with mock.patch('bnb.notify.send', side_effect=fake_send):
            self.client.post('/compte/', {'phone': '+243 81 555 1201'})
        code = sent['text'].split('code de connexion est ')[1][:6]
        self.client.post('/compte/code/', {'code': '000000' if code != '000000' else '111111'})
        self.assertIsNone(self.client.session.get('client_id'))
        r = self.client.post('/compte/code/', {'code': code})
        self.assertRedirects(r, '/compte/', fetch_redirect_response=False)
        c = Customer.objects.get(phone='243815551201')
        r = self.ok('/compte/')
        self.assertContains(r, 'BNB-1001')  # commande passée avant la création du compte
        self.client.post('/compte/favori/p01/')
        self.assertTrue(c.favorites.filter(product_id='p01').exists())
        self.client.post('/compte/', {'act': 'addr', 'label': 'Bureau', 'commune': 'Gombe', 'addr': 'Bd du 30 Juin 12'})
        data = json.loads(self.ok('/compte/donnees/').content)
        self.assertEqual(data['compte']['telephone'], '243815551201')
        self.assertTrue(data['commandes'])
        self.assertContains(self.ok('/compte/?t=adresses'), 'Bd du 30 Juin 12')
        self.client.post('/compte/', {'act': 'delete', 'confirm': 'SUPPRIMER'})
        self.assertFalse(Customer.objects.filter(pk=c.pk).exists())
        self.assertTrue(Order.objects.filter(num='BNB-1001').exists())


class DoubleVerificationTests(BnbTestCase):
    def test_totp_connexion_codes_de_secours_et_appareils(self):
        u = self.user(OWNER)
        self.client.force_login(u)
        self.client.post('/securite/', {'act': 'begin'})
        u.refresh_from_db()
        secret = security.secret_of(u)
        self.assertEqual(len(secret), 32)
        r = self.client.post('/securite/', {'act': 'enable', 'code': security.code_at(secret)})
        u.refresh_from_db()
        self.assertTrue(u.totp_on)
        codes = r.context['codes']
        self.assertEqual(len(codes), 8)
        c = self.client_class(HTTP_USER_AGENT='Mozilla/5.0 (Linux; Android 14) Chrome/130')
        r = c.post('/connexion/', {'login': OWNER, 'password': PW})
        self.assertRedirects(r, '/connexion/code/', fetch_redirect_response=False)
        self.assertNotIn('_auth_user_id', c.session)
        c.post('/connexion/code/', {'code': '000000'})
        self.assertNotIn('_auth_user_id', c.session)
        r = c.post('/connexion/code/', {'code': codes[0]})
        self.assertIn('_auth_user_id', c.session)
        u.refresh_from_db()
        self.assertEqual(len(u.recovery), 7)  # code de secours utilisable une seule fois
        d = UserDevice.objects.get(session_key=c.session.session_key)
        self.assertEqual(d.label, 'Chrome sur Android')
        self.assertFalse(Notice.objects.filter(event='connexion').exists())  # premier appareil : pas d'alerte
        c2 = self.client_class(HTTP_USER_AGENT='Mozilla/5.0 (Windows NT 10.0) Firefox/130')
        c2.post('/connexion/', {'login': OWNER, 'password': PW})
        c2.post('/connexion/code/', {'code': codes[1]})
        self.assertTrue(Notice.objects.filter(event='connexion', to='+243815550101').exists())  # nouvel appareil : alerte SMS
        r = self.client.post('/securite/', {'act': 'logout_device', 'id': d.id})
        self.assertNotIn('_auth_user_id', c.get('/boutique/tableau/').wsgi_request.session)

    def test_obligatoire_pour_la_console(self):
        sup = self.user(SUPER)
        security.begin(sup)
        sup.refresh_from_db()
        security.enable(sup, security.code_at(security.secret_of(sup)))
        self.client.force_login(sup)
        self.client.post('/console/reglages/', {'act': 'credit', 'credit_mode': 'off', 'require_2fa': '1'})
        self.assertTrue(PlatformConfig.get().require_2fa_console)
        self.client.force_login(self.user(FIN))
        self.assertRedirects(self.client.get('/console/apercu/'), '/securite/', fetch_redirect_response=False)
        self.assertContains(self.ok('/securite/'), 'Obligatoire pour l’équipe BNB')


class DemoGestionTests(BnbTestCase):
    def test_pages_des_modules(self):
        self.owner()
        for m, txt in [('cloture', 'Clôture de caisse'), ('retours', 'Retours et échanges'), ('inventaire', 'Inventaire'), ('promos', 'BIENVENUE10'),
                       ('factures', 'Factures normalisées')]:
            self.assertContains(self.ok(f'/boutique/{m}/'), txt)
        self.assertContains(self.ok('/boutique/promos/?new=1'), 'Nouvelle promotion')
        self.assertContains(self.ok('/securite/'), 'Double vérification')
        self.assertContains(self.client_class().get('/confidentialite/'), 'Vos droits')
        self.assertTrue(User.objects.filter(totp_on=False).exists())
        call_command('check')
