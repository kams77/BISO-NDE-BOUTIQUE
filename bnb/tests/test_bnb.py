"""Tests de BNB : pages, parcours d'achat, Espace boutique, Console, validation, LivBNB, sécurité."""
import json
from decimal import Decimal

from django.core.management import call_command
from django.test import TestCase

from bnb import services as S
from bnb import vippi
from bnb.models import (Agent, LoyaltyMember, Order, Product, Sale, Shop, Transfer, User, ValidationStep, Variant, WalletEntry)
from bnb.utils import login_key

PW = 'Kin2026!demo'


class BnbTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('bnb_demo', password=PW, verbosity=0)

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
                                            'pay': 'mobile', 'op': 'M-Pesa', 'total': '0.01', 'price': '0.01'})
        self.assertRedirects(r, '/commande/merci/')
        o = Order.objects.get(customer_phone='+243 81 999 0001')
        self.assertEqual(o.total, v.product.unit_price(v, 2) * 2)
        self.assertTrue(o.paid)
        self.assertTrue(o.vippi_ref.startswith('VP-'))
        v.refresh_from_db()
        self.assertEqual(v.qty, q0 - 2)
        self.assertIn(o.liv, ('proposee', 'aucun'))
        self.ok('/commande/merci/')
        self.ok('/suivi/')
        self.ok(f'/suivi/{o.id}/livraison/')

    def test_stock_insuffisant_refuse(self):
        v = Variant.objects.filter(product_id='p01').first()
        with self.assertRaises(S.BnbError):
            S.place_orders([(v.id, v.qty + 5)], {'name': 'X', 'phone': '+243 81 999 0002', 'commune': 'Gombe', 'addr': 'a'}, 'mobile')

    def test_inscription_boutique(self):
        r = self.client.post('/creer/', {'name': 'Boutique Test Kin', 'owner': 'Jean Test', 'phone': '+243 81 777 0001', 'commune': 'Lemba',
                                         'type': 'detail', 'sector': 'femme', 'plan': 'essentiel', 'pays': ['mobile', 'livraison'],
                                         'password': 'MotDePasse2026', 'password2': 'MotDePasse2026'})
        self.assertRedirects(r, '/boutique/', fetch_redirect_response=False)
        s = Shop.objects.get(name='Boutique Test Kin')
        self.assertEqual(s.status, 'attente')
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
        self.owner()
        s = Shop.objects.get(pk='s1')
        b = s.balance()
        self.client.post('/boutique/portefeuille/', {'act': 'withdraw', 'amount': str(b + 1000), 'op': 'M-Pesa', 'phone': s.phone})
        self.assertEqual(s.balance(), b)
        self.client.post('/boutique/portefeuille/', {'act': 'recharge', 'amount': '100', 'op': 'M-Pesa'})
        self.client.post('/boutique/portefeuille/', {'act': 'withdraw', 'amount': '20', 'op': 'M-Pesa', 'phone': s.phone})
        self.assertEqual(s.balance(), b + 80)
        e = WalletEntry.objects.filter(shop=s, type='retrait').first()
        self.assertEqual(e.integrity(), 'ok')
        self.client.post('/boutique/forfait/', {'plan': 'pro'})
        self.assertEqual(s.balance(), b + 80 - Decimal('25'))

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
        r = self.client.post('/livbnb/', {'act': 'login', 'agent': a.id, 'code': 'mauvais'})
        self.assertIsNone(self.client.session.get('agent_id'))
        self.client.post('/livbnb/', {'act': 'login', 'agent': a.id, 'code': a.code})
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
        c.get('/suivi/?tel=' + o.customer_phone)
        self.assertEqual(c.get(f'/suivi/{o.id}/livraison/').status_code, 200)
        c.post(f'/suivi/{o.id}/recu/')
        o.refresh_from_db()
        self.assertEqual(o.liv, 'recue')
        self.client.post('/livbnb/', {'act': 'validate', 'id': o.id})
        o.refresh_from_db()
        self.assertEqual((o.liv, o.status), ('validee', 'livree'))
        self.assertTrue(WalletEntry.objects.filter(ref=o.id, type='reversement').exists())
        self.assertTrue(o.loyalty_points > 0)

    def test_suivi_d_un_autre_client_refuse(self):
        o = Order.objects.get(pk='o15')
        self.client.get('/suivi/?tel=%2B243810000000')
        self.ok(f'/suivi/{o.id}/livraison/', 404)

    def test_notification_vippi_signee(self):
        o = Order.objects.filter(paid=False).first()
        body = json.dumps({'event': 'payment.succeeded', 'order': o.num, 'ref': 'VP-TEST'}).encode()
        r = self.client.post('/api/vippi/notification/', body, content_type='application/json', HTTP_X_VIPPI_SIGNATURE='faux')
        self.assertEqual(r.status_code, 403)
        r = self.client.post('/api/vippi/notification/', body, content_type='application/json', HTTP_X_VIPPI_SIGNATURE=vippi.sign(body))
        self.assertEqual(r.status_code, 200)
        o.refresh_from_db()
        self.assertTrue(o.paid)
