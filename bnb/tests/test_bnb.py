"""Tests de BNB : pages, parcours d'achat, Espace boutique, Console, validation, LivBNB, sécurité."""
import json
from decimal import Decimal

from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings

from bnb import access
from bnb import constants as C
from bnb import geo
from bnb import payments
from bnb import services as S
from bnb.tests.fakes import FakePawaPay, SmsBox
from bnb.models import (Agent, Notice, LoyaltyMember, Order, Product, Repair, Sale, Shop, Transfer, User, ValidationStep, Variant, WalletEntry,
                        Warranty)
from bnb.utils import login_key, phone9

PW = 'Kin2026!demo'


@override_settings(PAWAPAY_TOKEN='jeton-de-test', PAWAPAY_ENV='sandbox', SMS_PROVIDER='africastalking', SMS_FALLBACK='',
                   WHATSAPP_PROVIDER='', MAPTILER_KEY='', ORS_KEY='', NOTIFY_SYNC=True,
                   BACKUP_KEY='dGVzdC1jbGUtZGUtc2F1dmVnYXJkZS0zMi1vY3RldHM', S3_BACKUP_BUCKET='', S3_BUCKET='')
class BnbTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('bnb_demo', password=PW, verbosity=0)
        User.objects.filter(kind='admin').update(totp_on=True)  # double vérification obligatoire pour l'équipe BNB

    def setUp(self):
        from django.core.cache import cache
        cache.clear()  # limites d'envoi et de connexion remises à zéro entre deux tests
        from django.utils import translation
        translation.activate('fr')  # langue par défaut (un test précédent a pu en activer une autre)
        self.pawapay = FakePawaPay()  # l'API pawaPay et le fournisseur SMS sont remplacés par des doublures
        self.sms = SmsBox()
        for target, fake in (('bnb.pawapay._request', self.pawapay), ('bnb.notify._via', self.sms)):
            p = mock.patch(target, side_effect=fake)
            p.start()
            self.addCleanup(p.stop)

    def pay(self, orders):
        """Le client valide le paiement sur son téléphone : pawaPay le confirme (état relu auprès de l'API)."""
        o = orders[0] if isinstance(orders, list) else orders
        o.refresh_from_db()
        payments.refresh(o.payment, force=True)
        for x in (orders if isinstance(orders, list) else [orders]):
            x.refresh_from_db()
        return orders

    def signup(self, data, client=None):
        """« Créer ma boutique » : code SMS reçu sur le téléphone du responsable, conditions acceptées."""
        c = client or self.client
        r = c.post('/inscription/code/', {'phone': data['phone']})
        assert r.status_code == 200, r.content
        return c.post('/creer/', dict(data, phone_code=self.sms.code(data['phone']), cgu='1'))

    def agent_login(self, a, client=None):
        """Connexion LivBNB : numéro du livreur et code reçu par SMS (nouveau code créé pour le test)."""
        c = client or self.client
        code = S.new_agent_code(a)
        a.refresh_from_db()
        c.post('/livbnb/', {'act': 'login', 'phone': a.phone, 'code': code})
        return c

    def track_as(self, phone, client=None):
        """Suivi déjà ouvert avec le code reçu par SMS sur ce numéro."""
        c = client or self.client
        s = c.session
        s['verified'], s['track'] = [phone9(phone)], phone
        s.save()
        return c

    def user(self, phone):
        return User.objects.get(username=login_key(phone))

    def owner(self, phone='+243 81 555 0101', shop='s1'):
        self.client.force_login(self.user(phone))
        self.client.post('/boutique/etablissement/', {'shop': shop})

    def ok(self, url, code=200):
        r = self.client.get(url)
        self.assertEqual(r.status_code, code, f'{url} → {r.status_code}')
        return r


class MarketTests(BnbTestCase):
    def test_pages_publiques(self):
        for url in ['/', '/articles/', '/articles/?seg=quinc', '/articles/?q=robe&sort=asc', '/articles/?cat=femme&commune=Gombe',
                    '/a/p01/', '/b/s1/', '/panier/', '/suivi/?tel=%2B243895551205', '/creer/', '/connexion/', '/connexion/?espace=console',
                    '/livbnb/', '/livbnb.webmanifest', '/sw.js']:
            self.ok(url)

    def test_article_non_publie_introuvable(self):
        p = Product.objects.get(pk='p41')  # article du dépôt, non publié
        self.ok(f'/a/{p.id}/', 404)
        self.ok('/b/s5/', 404)  # boutique en attente de validation

    def test_commande_prix_et_stock_calcules_par_le_serveur(self):
        v = Variant.objects.filter(product_id='p01', qty__gt=1).first()
        q0 = v.qty
        self.client.post('/panier/', {'act': 'add', 'v': v.id, 'q': 2})
        r = self.client.post('/commande/', {'name': 'Client Test', 'phone': '+243 81 999 0001', 'commune': 'Gombe', 'addr': 'Av. Test 1',
                                            'pay': 'mobile', 'op': 'M-Pesa', 'total': '0.01', 'price': '0.01', 'cgv': '1'})
        self.assertRedirects(r, '/commande/merci/')
        o = Order.objects.get(customer_phone='+243 81 999 0001')
        self.assertEqual(o.total, v.product.unit_price(v, 2) * 2)
        # la demande de paiement est partie chez pawaPay : la commande attend la validation du client
        dep = self.pawapay.of('depot')[0]
        self.assertTrue(o.delivery_fee >= Decimal('2'))  # frais de livraison selon la distance, payés en plus
        self.assertEqual((dep['amount'], dep['currency'], dep['payer']['accountDetails']['phoneNumber']), (payments.P.amount_str(o.amount_due), 'USD', '243819990001'))
        self.assertFalse(o.paid)
        self.assertEqual((o.pay_state, o.liv), ('attente', ''))
        self.assertContains(self.ok('/commande/merci/'), 'Validez le paiement sur votre téléphone')
        with self.assertRaises(S.BnbError):
            S.order_step(o, 'confirmee')  # la boutique ne peut pas confirmer avant le paiement
        # rappel de pawaPay : BNB relit l'état auprès de l'API avant d'agir
        r = self.client.post('/api/pawapay/depot/', json.dumps({'depositId': o.payment_id, 'status': 'COMPLETED'}), content_type='application/json')
        self.assertEqual(r.status_code, 200)
        o.refresh_from_db()
        self.assertTrue(o.paid)
        self.assertEqual(o.pay_state, 'paye')
        self.assertTrue(o.pay_ref.startswith('PT-'))
        v.refresh_from_db()
        self.assertEqual(v.qty, q0 - 2)
        self.assertIn(o.liv, ('proposee', 'aucun'))
        self.assertContains(self.ok('/commande/merci/'), 'Paiement reçu')
        self.ok('/suivi/')
        self.ok(f'/suivi/{o.id}/livraison/')

    def test_stock_insuffisant_refuse(self):
        v = Variant.objects.filter(product_id='p01').first()
        with self.assertRaises(S.BnbError):
            S.place_orders([(v.id, v.qty + 5)], {'name': 'X', 'phone': '+243 81 999 0002', 'commune': 'Gombe', 'addr': 'a'}, 'mobile')

    def test_inscription_refusee_sans_code_sms(self):
        r = self.client.post('/creer/', {'name': 'Sans Code', 'owner': 'X', 'phone': '+243 81 777 0002', 'commune': 'Lemba', 'type': 'detail',
                                         'plan': 'essentiel', 'password': 'MotDePasse2026', 'password2': 'MotDePasse2026', 'cgu': '1', 'phone_code': '123456'})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Shop.objects.filter(name='Sans Code').exists())

    def test_inscription_boutique(self):
        r = self.signup({'name': 'Boutique Test Kin', 'owner': 'Jean Test', 'phone': '+243 81 777 0001', 'commune': 'Lemba',
                                         'type': 'detail', 'sector': 'femme', 'plan': 'essentiel', 'pays': ['mobile', 'livraison'],
                                         'password': 'MotDePasse2026', 'password2': 'MotDePasse2026'})
        self.assertRedirects(r, '/boutique/', fetch_redirect_response=False)
        s = Shop.objects.get(name='Boutique Test Kin')
        self.assertEqual(s.status, 'attente')
        self.assertEqual((s.account.terms_version, s.account.phone_verified), (C.TERMS_VERSION, True))
        self.assertNotIn(self.sms.code('+243 81 777 0001'), Notice.objects.filter(event='code_inscription').get().text)  # code masqué au journal
        self.ok('/boutique/tableau/')


class ShopTests(BnbTestCase):
    MODULES = ['tableau', 'commandes', 'caisse', 'articles', 'transferts', 'fidelite', 'etabs', 'portefeuille', 'livreurs', 'equipe', 'forfait', 'parametres']

    def test_tous_les_modules(self):
        self.owner()
        for m in self.MODULES:
            self.ok(f'/boutique/{m}/')
        self.ok('/boutique/articles/nouveau/')
        self.ok('/boutique/articles/p01/')
        self.ok('/boutique/caisse/?tel=%2B243895551205')
        self.ok('/boutique/fidelite/?m=1')

    def test_montants_lisibles_dans_les_formulaires(self):
        # Les champs numériques reçoivent un point décimal (45.00), jamais une virgule que le navigateur effacerait
        self.owner()
        html = self.ok('/boutique/articles/p01/').content.decode()
        self.assertRegex(html, r'name="price"[^>]*value="45(\.0+)?"')
        html = self.ok('/boutique/fidelite/').content.decode()
        self.assertNotRegex(html, r'value="\d+,\d')

    def test_depot_et_transfert(self):
        self.owner('+243 99 555 0303', 's11')
        for m in self.MODULES:
            r = self.client.get(f'/boutique/{m}/')
            self.assertIn(r.status_code, (200, 302))
        v = Variant.objects.filter(product__shop_id='s11', qty__gt=2).first()
        q0 = v.qty
        self.client.post('/boutique/transferts/', {'act': 'add', 'v': v.id, 'to': 's3'})
        self.client.post('/boutique/transferts/', {'act': 'add', 'v': v.id, 'to': 's3'})
        self.client.post('/boutique/transferts/', {'act': 'send', 'to': 's3', 'note': 'Test'})
        t = Transfer.objects.filter(from_shop_id='s11').order_by('-created').first()
        self.assertEqual(t.status, 'envoye')
        v.refresh_from_db()
        self.assertEqual(v.qty, q0 - 2)
        self.client.post('/boutique/etablissement/', {'shop': 's3'})
        self.ok('/boutique/transferts/')
        line = t.lines.first()
        self.client.post('/boutique/transferts/', {'act': 'receive', 'id': t.id, f'qr_{line.id}': 1})
        t.refresh_from_db()
        self.assertEqual(t.status, 'recu')
        self.assertEqual(t.gap(), 1)

    def test_caisse_et_fidelite(self):
        self.owner()
        v = Variant.objects.filter(product__shop_id='s1', qty__gt=0).first()
        self.client.post('/boutique/caisse/', {'act': 'add', 'v': v.id})
        r = self.client.post('/boutique/caisse/', {'act': 'pay', 'pay': 'especes', 'client': 'Daniel N.', 'phone': '+243 89 555 1205', 'use': '1'})
        sale = Sale.objects.filter(shop_id='s1').order_by('-created').first()
        self.assertRedirects(r, f'/boutique/ticket/{sale.id}/')
        self.assertTrue(sale.ly_gain >= 0)
        self.ok(f'/boutique/ticket/{sale.id}/')
        m = LoyaltyMember.objects.get(account_id='c1', phone9='895551205')
        self.assertEqual(m.events.first().ref[:6], 'Ticket')

    def test_isolation_entre_comptes(self):
        self.owner()
        self.client.post('/boutique/etablissement/', {'shop': 's3'})  # boutique d'un autre compte
        r = self.client.get('/boutique/tableau/')
        self.assertNotContains(r, 'Sapologie Store</h1>')
        self.ok('/boutique/articles/p11/', 404)  # article d'un autre compte : jamais affiché
        r = self.client.get('/console/')
        self.assertEqual(r.status_code, 302)

    def test_retrait_et_forfait(self):
        from datetime import timedelta
        from django.utils import timezone
        self.owner()
        s = Shop.objects.get(pk='s1')
        b = s.balance()
        # rechargement : demande de paiement pawaPay, crédité seulement quand pawaPay confirme
        self.client.post('/boutique/portefeuille/', {'act': 'recharge', 'amount': '100', 'op': 'M-Pesa', 'phone': s.phone})
        self.assertEqual(s.balance(), b)
        payments.refresh(s.payments.get(purpose='recharge'), force=True)
        self.assertEqual(s.balance(), b + 100)
        # retrait : numéro enregistré, délai de sécurité de 48 h, code SMS, plafond
        self.client.post('/boutique/portefeuille/', {'act': 'code', 'amount': '20'})
        self.assertEqual(s.balance(), b + 100)  # aucun numéro de retrait : refusé
        self.client.post('/boutique/portefeuille/', {'act': 'number', 'op': 'M-Pesa', 'phone': '081 555 0101'})
        s.refresh_from_db()
        self.assertEqual(s.payout_phone, '243815550101')
        self.client.post('/boutique/portefeuille/', {'act': 'code', 'amount': '20'})
        self.assertFalse(Notice.objects.filter(event='code_retrait').exists())  # délai de 48 h pas écoulé
        Shop.objects.filter(pk=s.pk).update(payout_since=timezone.now() - timedelta(hours=49))
        self.client.post('/boutique/portefeuille/', {'act': 'code', 'amount': str(b + 1000)})
        self.assertFalse(Notice.objects.filter(event='code_retrait').exists())  # plafond ou solde dépassé
        self.client.post('/boutique/portefeuille/', {'act': 'code', 'amount': '20'})
        code = self.sms.code()
        self.assertNotIn(code, Notice.objects.get(event='code_retrait').text)
        self.client.post('/boutique/portefeuille/', {'act': 'withdraw', 'amount': '20', 'code': '000000' if code != '000000' else '111111'})
        self.assertEqual(s.balance(), b + 100)  # mauvais code
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post('/boutique/portefeuille/', {'act': 'withdraw', 'amount': '20', 'code': code})
        self.assertEqual(s.balance(), b + 80)
        po = self.pawapay.of('versement')[0]
        self.assertEqual((po['amount'], po['recipient']['accountDetails']['phoneNumber']), ('20', '243815550101'))
        e = WalletEntry.objects.filter(shop=s, type='retrait').first()
        self.assertEqual((e.integrity(), e.status), ('ok', 'en_cours'))
        self.pawapay.final = 'FAILED'  # l'opérateur refuse : le montant revient au portefeuille
        payments.refresh(s.payments.get(purpose='retrait'), force=True)
        self.assertEqual(s.balance(), b + 100)
        self.client.post('/boutique/forfait/', {'plan': 'pro'})
        self.assertEqual(s.balance(), b + 100 - Decimal('25'))

    def test_commande_confirmee_par_la_boutique(self):
        self.owner()
        o = Order.objects.get(pk='o07')  # retrait en boutique
        self.client.post('/boutique/commandes/', {'act': 'step', 'id': o.id, 'k': 'expediee'})
        self.client.post('/boutique/commandes/', {'act': 'step', 'id': o.id, 'k': 'livree'})
        o.refresh_from_db()
        self.assertEqual(o.status, 'livree')
        self.assertEqual(o.commission, (o.total * o.rate / 100).quantize(Decimal('0.01')))
        self.assertTrue(WalletEntry.objects.filter(ref=o.id, type='commission').exists())


class ConsoleTests(BnbTestCase):
    def test_pages_super_admin(self):
        self.client.force_login(self.user('+243 81 555 0900'))
        for m in ['apercu', 'boutiques', 'validations', 'commandes', 'livreurs', 'portefeuille', 'reglages', 'equipe', 'journal']:
            self.ok(f'/console/{m}/')
        self.ok('/console/boutiques/s1/')
        self.ok('/console/validations/?f=all')

    def test_role_support_verrouille(self):
        self.client.force_login(self.user('+243 99 555 0903'))
        r = self.ok('/console/reglages/')
        self.assertContains(r, 'réservé aux rôles')

    def test_validation_trois_personnes(self):
        s = Shop.objects.get(pk='s5')
        sup, fin, mod = self.user('+243 81 555 0900'), self.user('+243 81 555 0901'), self.user('+243 82 555 0902')
        with self.assertRaises(S.BnbError):
            S.sign_step(s, sup)  # le super-admin ne signe pas la modération
        self.client.force_login(mod)
        for k in ('nif', 'tel'):
            self.client.post('/console/validations/', {'act': 'check', 'id': 's5', 'kind': 'kyc', 'key': k, 'on': '1'})
        self.client.post('/console/validations/', {'act': 'check', 'id': 's5', 'kind': 'vchk', 'key': 'contenu', 'on': '1'})
        self.client.post('/console/validations/', {'act': 'ok', 'id': 's5', 'note': 'RAS'})
        self.assertTrue(ValidationStep.objects.filter(shop=s, step='mod', ok=True).exists())
        # la même personne ne peut pas signer une deuxième étape
        mod.role = 'finance'
        mod.save()
        s.refresh_from_db()
        s.vchk = dict(s.vchk, forfait=True, vippi=True, momo=True)
        s.save()
        with self.assertRaises(S.BnbError):
            S.sign_step(s, mod)
        S.sign_step(s, fin)
        s.vchk = dict(s.vchk, revue=True)
        s.save()
        S.sign_step(s, sup)
        s.refresh_from_db()
        self.assertEqual(s.status, 'active')

    def test_refus_et_reexamen(self):
        s = Shop.objects.get(pk='s5')
        mod = self.user('+243 82 555 0902')
        S.refuse_step(s, mod, 'Documents incomplets')
        s.refresh_from_db()
        self.assertEqual((s.status, s.reject_step), ('refusee', 'mod'))
        S.reexamine(s, mod)
        s.refresh_from_db()
        self.assertEqual(s.status, 'attente')

    def test_equipe_console(self):
        self.client.force_login(self.user('+243 81 555 0900'))
        self.client.post('/console/equipe/', {'act': 'add', 'name': 'Nouveau Mod', 'role': 'moderation', 'phone': '+243 81 555 0977', 'password': 'Moder2026!'})
        u = self.user('+243 81 555 0977')
        self.assertEqual((u.kind, u.role), ('admin', 'moderation'))
        self.assertTrue(u.check_password('Moder2026!'))


class LivBnbTests(BnbTestCase):
    def test_livraison_complete(self):
        o = Order.objects.get(pk='o15')
        a = Agent.objects.get(pk=o.agent_id)
        code = S.new_agent_code(a)
        self.assertNotIn(code, a.code)  # seule l'empreinte du code est gardée
        self.assertNotIn(code, Notice.objects.filter(event='code_livreur').latest('created').text)  # code masqué au journal
        self.assertNotContains(self.client.get('/livbnb/'), a.name)  # aucune liste de livreurs avant la connexion
        self.client.post('/livbnb/', {'act': 'login', 'phone': a.phone, 'code': '000000' if code != '000000' else '111111'})
        self.assertIsNone(self.client.session.get('agent_id'))
        self.client.post('/livbnb/', {'act': 'login', 'phone': a.phone, 'code': code})
        self.assertEqual(self.client.session.get('agent_id'), a.id)
        r = self.ok('/livbnb/')
        token = r.context['token']
        self.ok('/livbnb/etat/')
        self.client.post('/livbnb/', {'act': 'accept', 'id': o.id})
        o.refresh_from_db()
        self.assertEqual(o.liv, 'acceptee')
        self.client.post('/livbnb/', {'act': 'take', 'id': o.id})
        o.refresh_from_db()
        self.assertEqual((o.liv, o.status), ('enroute', 'expediee'))
        # position GPS de l'application Android
        r = self.client.post('/api/livbnb/position/', json.dumps({'lat': -4.33, 'lng': 15.31, 'acc': 12}), content_type='application/json',
                             HTTP_AUTHORIZATION='Bearer ' + token)
        self.assertEqual(r.status_code, 200)
        a.refresh_from_db()
        self.assertTrue(a.gps_on())
        bad = self.client_class().post('/api/livbnb/position/', '{"lat":-4.3,"lng":15.3}', content_type='application/json', HTTP_AUTHORIZATION='Bearer faux')
        self.assertEqual(bad.status_code, 401)
        # le client confirme, le livreur valide
        c = self.client_class()
        self.track_as(o.customer_phone, c).get('/suivi/')
        self.assertEqual(c.get(f'/suivi/{o.id}/livraison/').status_code, 200)
        c.post(f'/suivi/{o.id}/recu/')
        o.refresh_from_db()
        self.assertEqual(o.liv, 'recue')
        # le livreur valide avec le code de remise reçu par SMS par le client, et sa position GPS
        hc = self.sms.code(o.customer_phone)
        self.assertEqual(len(hc), 4)
        self.assertNotIn(hc, Notice.objects.filter(event='code_remise').latest('created').text)
        self.client.post('/livbnb/', {'act': 'validate', 'id': o.id, 'code': '0000' if hc != '0000' else '1111'})
        o.refresh_from_db()
        self.assertEqual(o.liv, 'recue')  # mauvais code : rien n'est validé
        self.client.post('/livbnb/', {'act': 'validate', 'id': o.id, 'code': hc, 'lat': '-4.3300', 'lng': '15.3100', 'acc': '9'})
        o.refresh_from_db()
        self.assertEqual((o.liv, o.status), ('validee', 'livree'))
        self.assertEqual((o.pod_lat, o.pod_acc), (-4.33, 9))
        self.assertIsNotNone(o.pod_dist)
        self.assertTrue(WalletEntry.objects.filter(ref=o.id, type='reversement').exists())
        self.assertTrue(o.loyalty_points > 0)
        # le client note le livreur
        c.post(f'/suivi/{o.id}/livreur/', {'stars': '4', 'text': 'Poli et rapide'})
        o.refresh_from_db()
        self.assertEqual(o.agent_stars, 4)
        # déconnexion : le jeton GPS de l'application ne marche plus
        self.client.post('/livbnb/', {'act': 'logout'})
        self.assertIsNone(access.agent_from_token(token))

    def test_suivi_d_un_autre_client_refuse(self):
        o = Order.objects.get(pk='o15')
        self.track_as('+243810000000').get('/suivi/')
        self.ok(f'/suivi/{o.id}/livraison/', 404)

    def test_rappel_pawapay_jamais_cru_sur_parole(self):
        v = Variant.objects.filter(product__shop_id='s1', qty__gt=1).first()
        o = S.place_orders([(v.id, 1)], {'name': 'Ruth K.', 'phone': '+243 81 222 3344', 'commune': 'Gombe', 'addr': 'Av. 1'}, 'mobile', 'M-Pesa')[0]
        self.pawapay.final = 'FAILED'  # pawaPay dit « échoué », même si un faux rappel dit « réussi »
        self.client.post('/api/pawapay/depot/', json.dumps({'depositId': o.payment_id, 'status': 'COMPLETED'}), content_type='application/json')
        o.refresh_from_db()
        self.assertFalse(o.paid)
        self.assertEqual((o.status, o.pay_state), ('annulee', 'echec'))
        v2 = Variant.objects.get(pk=v.pk)
        self.assertEqual(v2.qty, v.qty)  # stock rendu
        # rappel pour une opération inconnue : ignoré
        r = self.client.post('/api/pawapay/depot/', json.dumps({'depositId': '00000000-0000-4000-8000-000000000000'}), content_type='application/json')
        self.assertEqual(r.json(), {'ok': True, 'known': False})

    def test_paiement_refuse_par_l_operateur(self):
        v = Variant.objects.filter(product__shop_id='s1', qty__gt=1).first()
        self.pawapay.reject = 'INVALID_PHONE_NUMBER'
        with self.assertRaisesMessage(S.BnbError, 'numéro Mobile Money'):
            S.place_orders([(v.id, 1)], {'name': 'Ruth K.', 'phone': '+243 81 222 3344', 'commune': 'Gombe', 'addr': 'Av. 1'}, 'mobile', 'M-Pesa')
        o = Order.objects.filter(customer_phone='+243 81 222 3344').latest('created')
        self.assertEqual(o.status, 'annulee')

    def test_annulation_rembourse_par_pawapay(self):
        v = Variant.objects.filter(product__shop_id='s1', qty__gt=1).first()
        o = self.pay(S.place_orders([(v.id, 1)], {'name': 'Ruth K.', 'phone': '+243 81 222 3344', 'commune': 'Gombe', 'addr': 'Av. 1'}, 'mobile', 'M-Pesa'))[0]
        self.assertTrue(o.paid)
        with self.captureOnCommitCallbacks(execute=True):
            S.order_step(o, 'annulee')
        ref = self.pawapay.of('remboursement')[0]
        self.assertEqual((ref['depositId'], ref['amount']), (o.payment_id, payments.P.amount_str(o.amount_due)))  # frais de livraison compris
        p = o.refund_payments.get()
        payments.refresh(p, force=True)
        o.refresh_from_db()
        self.assertEqual(o.pay_state, 'rembourse')

    def test_pawapay_absent_paiement_mobile_ferme(self):
        v = Variant.objects.filter(product__shop_id='s1', qty__gt=1).first()
        with self.settings(PAWAPAY_TOKEN=''):
            with self.assertRaisesMessage(S.BnbError, 'pas encore ouvert'):
                S.place_orders([(v.id, 1)], {'name': 'R', 'phone': '+243 81 222 3344', 'commune': 'Gombe', 'addr': 'a'}, 'mobile', 'M-Pesa')


class ElectroTests(BnbTestCase):
    """Rayon Électro : électroménager, téléphones, numéros de série, garanties, SAV et livraison des articles encombrants."""
    OWNER = '+243 97 555 0808'

    def vid(self, name, size, color):
        return Variant.objects.get(product__name=name, size=size, color=color)

    def test_rayon_electro_au_market(self):
        r = self.ok('/')
        self.assertContains(r, 'Électro')
        r = self.ok('/articles/?seg=electro')
        self.assertContains(r, 'Galaxy A15')
        self.assertContains(r, 'Réfrigérateur combiné 300 L')
        self.assertNotContains(r, 'Robe portefeuille')
        self.assertContains(r, 'Garantie 12 mois')
        r = self.ok('/articles/?seg=electro&brand=Samsung')
        self.assertContains(r, 'Galaxy A15')
        self.assertNotContains(r, 'Spark 20')
        r = self.ok('/articles/?seg=electro&cond=reconditionne')
        self.assertContains(r, 'iPhone 12')
        self.assertNotContains(r, 'Galaxy A15')
        p = Product.objects.get(name='Réfrigérateur combiné 300 L')
        r = self.ok(f'/a/{p.id}/')
        self.assertContains(r, 'Caractéristiques')
        self.assertContains(r, 'Garantie 24 mois')
        self.assertContains(r, 'Livraison LivBNB en voiture')
        self.assertContains(r, 'Version et couleur')

    def test_inscription_boutique_electro(self):
        r = self.signup({'name': 'Kin Électro Test', 'owner': 'Rachel Test', 'phone': '+243 81 777 0009', 'commune': 'Limete',
                                         'type': 'electro', 'sector': 'telephonie', 'plan': 'essentiel', 'pays': ['mobile', 'retrait'],
                                         'password': 'MotDePasse2026', 'password2': 'MotDePasse2026'})
        self.assertRedirects(r, '/boutique/', fetch_redirect_response=False)
        s = Shop.objects.get(name='Kin Électro Test')
        self.assertEqual((s.type, s.segment), ('electro', 'electro'))
        r = self.ok('/boutique/sav/')
        self.assertContains(r, 'Garanties et SAV')
        r = self.ok('/boutique/articles/nouveau/')
        self.assertContains(r, 'Numéro de série ou IMEI')
        self.assertNotContains(r, 'Tissu wax')

    def test_module_sav_reserve_aux_boutiques_electro(self):
        self.owner()
        r = self.client.get('/boutique/sav/')
        self.assertRedirects(r, '/boutique/tableau/', fetch_redirect_response=False)

    def test_article_electro_enregistre(self):
        self.owner(self.OWNER, 's12')
        r = self.client.post('/boutique/articles/nouveau/', {
            'name': 'Bouilloire 1,7 L', 'cat': 'petitmenager', 'kind': 'mixeur', 'color': '#ef4444', 'price': '19.50', 'el': '1',
            'brand': 'Philips', 'model': 'HD9350', 'condition': 'neuf', 'warranty_months': '12', 'bulky': '',
            'specs': 'Capacité : 1,7 L\nPuissance : 2 200 W\n', 'v_size': ['1,7 L'], 'v_color': ['Inox'], 'v_qty': ['8'], 'v_price': [''],
            'published': '1'})
        self.assertEqual(r.status_code, 302)
        p = Product.objects.get(name='Bouilloire 1,7 L')
        self.assertEqual((p.brand, p.model, p.warranty_months, p.serial_tracked, p.segment), ('Philips', 'HD9350', 12, False, 'electro'))
        self.assertEqual(p.specs, [['Capacité', '1,7 L'], ['Puissance', '2 200 W']])
        html = self.ok(f'/boutique/articles/{p.id}/').content.decode()
        self.assertIn('Capacité : 1,7 L', html)

    def test_caisse_imei_obligatoire_et_garantie(self):
        self.owner(self.OWNER, 's13')
        v = self.vid('Galaxy A15', '128 Go', 'Bleu')
        q0 = v.qty
        self.client.post('/boutique/caisse/', {'act': 'add', 'v': v.id})
        n = Sale.objects.count()
        self.client.post('/boutique/caisse/', {'act': 'pay', 'pay': 'especes', 'client': 'Joël K.', 'phone': ''})
        self.assertEqual(Sale.objects.count(), n, 'vente refusée sans IMEI')
        r = self.client.post('/boutique/caisse/', {'act': 'pay', 'pay': 'especes', 'client': 'Joël K.', 'phone': '', f'sn_{v.id}': '352611093399001'})
        sale = Sale.objects.order_by('-created').first()
        self.assertRedirects(r, f'/boutique/ticket/{sale.id}/', fetch_redirect_response=False)
        w = Warranty.objects.get(sale=sale)
        self.assertEqual((w.serial, w.months, w.client), ('352611093399001', 12, 'Joël K.'))
        self.assertTrue(w.is_active)
        v.refresh_from_db()
        self.assertEqual(v.qty, q0 - 1)
        r = self.ok(f'/boutique/ticket/{sale.id}/')
        self.assertContains(r, '352611093399001')
        self.assertContains(r, 'Garantie')
        # le même numéro ne se vend pas deux fois
        with self.assertRaises(S.BnbError):
            S.pos_sale(Shop.objects.get(pk='s13'), [(v.id, 1)], 'especes', serials={v.id: '352611093399001'})

    def test_commande_numeros_de_serie_puis_garantie(self):
        v = self.vid('Smart TV LED', '43 pouces', 'Noir')
        o = S.place_orders([(v.id, 1)], {'name': 'Aline M.', 'phone': '+243 81 999 0101', 'commune': 'Kalamu'}, 'retrait')[0]
        self.owner(self.OWNER, 's13')
        self.client.post('/boutique/commandes/', {'act': 'step', 'id': o.id, 'k': 'confirmee'})
        it = o.items.get()
        self.client.post('/boutique/commandes/', {'act': 'serials', 'id': o.id, f'sn_{it.pk}': 'hs43a4-778812'})
        it.refresh_from_db()
        self.assertEqual(it.serials, 'HS43A4-778812')
        self.client.post('/boutique/commandes/', {'act': 'step', 'id': o.id, 'k': 'expediee'})
        self.client.post('/boutique/commandes/', {'act': 'step', 'id': o.id, 'k': 'livree'})
        o.refresh_from_db()
        self.assertEqual(o.status, 'livree')
        w = Warranty.objects.get(order=o)
        self.assertEqual((w.serial, w.months, w.phone), ('HS43A4-778812', 12, '+243 81 999 0101'))
        c = self.client_class()
        r = self.track_as('+243819990101', c).get('/suivi/')
        self.assertContains(r, 'HS43A4-778812')

    def test_sav_garantie_reparation_echange_et_hors_garantie(self):
        self.owner(self.OWNER, 's13')
        w = Warranty.objects.get(serial='356938104512347')
        r = self.ok('/boutique/sav/?q=356938104512347')
        self.assertContains(r, 'Smartphone Spark 20')
        r = self.ok('/boutique/sav/?q=%2B243895551205')
        self.assertContains(r, '356938104512347')
        self.client.post('/boutique/sav/', {'act': 'open', 'w': w.id, 'problem': 'Écran noir au démarrage.'})
        rep = Repair.objects.get(warranty=w)
        self.assertTrue(rep.under_warranty)
        self.assertEqual((rep.client, rep.status, rep.quote), ('Daniel N.', 'recu', Decimal('0')))
        # échange : le numéro de l'appareil neuf est obligatoire, puis reprend la garantie
        with self.assertRaises(S.BnbError):
            S.repair_step(rep, 'echange', 'Carte mère hors service')
        self.client.post('/boutique/sav/', {'act': 'step', 'id': rep.id, 'k': 'echange', 'note': 'Carte mère hors service', 'new_serial': '356938104577777'})
        rep.refresh_from_db()
        w.refresh_from_db()
        self.assertEqual((rep.status, w.serial), ('echange', '356938104577777'))
        self.assertEqual([h['s'] for h in rep.hist], ['recu', 'echange'])
        # hors garantie, sur devis ; refus sans raison impossible
        self.client.post('/boutique/sav/', {'act': 'open', 'name': 'Tablette Lenovo', 'client': 'Rose B.', 'phone': '+243 82 444 1000',
                                            'problem': 'Batterie gonflée', 'quote': '30'})
        hg = Repair.objects.get(name='Tablette Lenovo')
        self.assertEqual((hg.under_warranty, hg.quote), (False, Decimal('30.00')))
        with self.assertRaises(S.BnbError):
            S.repair_step(hg, 'refuse', '')
        for k in ('reparation', 'pret', 'rendu'):
            self.client.post('/boutique/sav/', {'act': 'step', 'id': hg.id, 'k': k, 'note': ''})
        hg.refresh_from_db()
        self.assertEqual(hg.status, 'rendu')
        self.ok('/boutique/sav/')
        # une autre boutique ne voit pas ces prises en charge
        self.owner()
        self.assertEqual(self.client.post('/boutique/commandes/', {'act': 'serials', 'id': Order.objects.filter(shop_id='s13').first().id}).status_code, 404)

    def test_livraison_encombrante_reservee_aux_livreurs_en_voiture(self):
        o = Order.objects.get(customer_name='Nadine T.', shop_id='s12')
        self.assertTrue(o.bulky)
        self.assertEqual(o.liv, 'aucun')
        Agent.objects.filter(vehicle='voiture').update(online=True)
        o.tried = []
        S.dispatch(o)
        o.refresh_from_db()
        self.assertEqual((o.liv, o.agent.vehicle), ('proposee', 'voiture'))

    def test_dessins_des_appareils(self):
        from pathlib import Path
        from bnb import constants as C
        js = (Path(__file__).resolve().parents[1] / 'static' / 'bnb' / 'js' / 'bnb.js').read_text(encoding='utf-8')
        for k in C.EL_KINDS:
            self.assertIn(f' {k}:(c,d)=>', js)


class CarteTests(BnbTestCase):
    """Vraie carte : emplacements réels, cartes de suivi, carte des livreurs, mission envoyée à l'application Android."""

    def mission(self):
        o = Order.objects.filter(liv='proposee').select_related('agent', 'shop').first()
        self.assertIsNotNone(o, 'une mission proposée dans la démonstration')
        return o

    def login_shop_of(self, o):
        u = User.objects.filter(account=o.shop.account, role='proprietaire').first()
        self.client.force_login(u)
        self.client.post('/boutique/etablissement/', {'shop': o.shop_id})

    def test_bibliotheque_de_cartes_presente(self):
        from pathlib import Path
        base = Path(__file__).resolve().parents[1] / 'static' / 'bnb'
        self.assertTrue((base / 'vendor' / 'leaflet' / 'leaflet.js').exists())
        self.assertTrue((base / 'js' / 'bnb-map.js').exists())
        self.assertContains(self.ok('/'), 'bnb-map.js')

    def test_emplacement_de_la_boutique(self):
        self.owner()
        s = Shop.objects.get(pk='s1')
        data = {'name': s.name, 'phone': s.phone, 'commune': s.commune, 'desc': s.desc, 'color': s.color, 'listed': '1', 'pays': ['mobile'],
                'lat': '-4.3105', 'lng': '15.2987'}
        self.client.post('/boutique/parametres/', data)
        s.refresh_from_db()
        self.assertEqual((s.lat, s.lng), (-4.3105, 15.2987))
        self.assertEqual(geo.shop_ll(s), {'lat': -4.3105, 'lng': 15.2987})
        html = self.ok('/boutique/parametres/').content.decode()
        self.assertIn('value="-4.3105"', html)
        self.assertContains(self.ok('/b/s1/'), 'Itinéraire vers la boutique')
        # une position hors de Kinshasa (Paris) est refusée : retour au centre de la commune
        self.client.post('/boutique/parametres/', dict(data, lat='48.8566', lng='2.3522'))
        s.refresh_from_db()
        self.assertIsNone(s.lat)

    def test_position_de_livraison_du_client(self):
        v = Variant.objects.filter(product__shop_id='s1', qty__gt=2).first()
        o = S.place_orders([(v.id, 1)], {'name': 'Ruth K.', 'phone': '+243 81 222 3344', 'commune': 'Lingwala', 'addr': 'Av. Kasa-Vubu 14', 'lat': '-4.3221', 'lng': '15.3011'}, 'mobile', 'M-Pesa')[0]
        self.assertEqual((o.dest_lat, o.dest_lng), (-4.3221, 15.3011))
        self.assertEqual(geo.dest_ll(o), {'lat': -4.3221, 'lng': 15.3011})
        o2 = S.place_orders([(v.id, 1)], {'name': 'Ruth K.', 'phone': '+243 81 222 3344', 'commune': 'Lingwala', 'addr': 'Av. Kasa-Vubu 14', 'lat': '5', 'lng': '5'}, 'mobile', 'M-Pesa')[0]
        self.assertIsNone(o2.dest_lat)
        r = self.client.get('/commande/')
        self.assertEqual(r.status_code, 302)  # panier vide : retour au panier

    def test_carte_de_suivi_client_et_itineraire_livreur(self):
        o = self.mission()
        Agent.objects.filter(pk=o.agent_id).update(vehicle='moto')
        S.agent_accept(o.agent, o)
        r = self.track_as(o.customer_phone).get('/suivi/')
        self.assertContains(r, 'lmap lmap-client')
        self.assertContains(r, '&quot;kind&quot;: &quot;order&quot;')
        c = self.client_class()
        self.agent_login(o.agent, c)
        r = c.get('/livbnb/etat/')
        self.assertContains(r, 'lmap lmap-agent')
        self.assertContains(r, 'href="geo:')  # application de cartes du téléphone, aucun lien vers un autre site
        self.assertContains(r, 'data-nav="')
        self.assertContains(r, 'data-mode="l"')  # moto : navigation deux-roues
        self.assertNotContains(r, 'google.com')
        self.assertContains(r, 'Itinéraire vers la boutique')

    def test_api_position_renvoie_la_mission(self):
        from bnb import access
        o = self.mission()
        a = o.agent
        Agent.objects.filter(pk=a.pk).update(online=True)
        r = self.client.post('/api/livbnb/position/', data=json.dumps({'lat': -4.33, 'lng': 15.31, 'acc': 12}), content_type='application/json',
                             HTTP_AUTHORIZATION='Bearer ' + access.agent_token(a))
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertTrue(d['online'])
        self.assertEqual((d['mission']['num'], d['mission']['state']), (o.num, 'proposee'))
        self.assertEqual(d['mission']['expires'], 180)
        idle = Agent.objects.exclude(pk=a.pk).filter(status='actif').exclude(orders__liv__in=['proposee', 'acceptee', 'enroute', 'recue']).first()
        r = self.client.post('/api/livbnb/position/', data=json.dumps({'lat': -4.33, 'lng': 15.31}), content_type='application/json',
                             HTTP_AUTHORIZATION='Bearer ' + access.agent_token(idle))
        self.assertIsNone(r.json()['mission'])

    def test_cartes_cote_boutique_et_console(self):
        o = self.mission()
        S.agent_accept(o.agent, o)
        self.login_shop_of(o)
        self.assertContains(self.ok('/boutique/livreurs/'), 'lmap lmap-fleet')
        self.assertContains(self.ok('/boutique/livreurs/?carte=1'), 'lmap lmap-fleet')
        r = self.ok('/boutique/commandes/')
        self.assertContains(r, f'/boutique/commandes/{o.id}/livraison/')
        self.assertContains(self.ok(f'/boutique/commandes/{o.id}/livraison/'), 'lmap lmap-shop')
        other = Order.objects.exclude(shop=o.shop).first()
        self.assertEqual(self.client.get(f'/boutique/commandes/{other.id}/livraison/').status_code, 404)
        self.client.force_login(self.user('+243 81 555 0900'))
        self.assertContains(self.ok('/console/livreurs/'), 'lmap lmap-fleet')
        self.assertContains(self.ok('/console/livreurs/?carte=1'), o.num)
