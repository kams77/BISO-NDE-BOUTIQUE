"""Tests des branchements réels : pawaPay, SMS en file, livraison (frais, espèces, gains), planificateur, stockage,
sauvegardes, séquestre des clés, supervision et sécurité. Les services extérieurs sont remplacés par des doublures."""
import json
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.test import override_settings
from django.utils import timezone

from bnb import delivery, notify, payments, worker
from bnb import pawapay as P
from bnb import services as S
from bnb.models import AgentEntry, AuditLog, ErrorEvent, Job, Notice, Order, Payment, PlatformConfig, Shop, User, Variant

from .test_bnb import BnbTestCase

SUPER = '+243 81 555 0900'


class PawaPayFormatTests(BnbTestCase):
    def test_formats_de_l_api(self):
        self.assertEqual(P.amount_str(Decimal('15.00')), '15')
        self.assertEqual(P.amount_str(Decimal('15.50')), '15.5')
        self.assertEqual(P.amount_str(Decimal('100')), '100')
        self.assertEqual(P.msisdn('081 234 56 78'), '243812345678')
        self.assertEqual(P.msisdn('+243 99 123 4567'), '243991234567')
        with self.assertRaises(P.PawaPayError):
            P.msisdn('12345')
        self.assertEqual(P.customer_message('BNB-AB12 · commande'), 'BNB AB12 commande')
        self.assertEqual(P.provider_for('Airtel Money'), 'AIRTEL_COD')

    def test_pawapay_injoignable_puis_verifie(self):
        v = Variant.objects.filter(product__shop_id='s1', qty__gt=1).first()
        self.pawapay.down = True
        orders = S.place_orders([(v.id, 1)], {'name': 'R', 'phone': '+243 81 222 3344', 'commune': 'Gombe', 'addr': 'a'}, 'mobile', 'M-Pesa')
        p = Payment.objects.get(pk=orders[0].payment_id)
        self.assertEqual(p.status, 'cree')  # pas de réponse : rien n'est supposé
        self.pawapay.down = False
        Payment.objects.filter(pk=p.pk).update(next_check=timezone.now())
        payments.check_due()
        p.refresh_from_db()
        self.assertEqual(p.status, 'echoue')  # pawaPay ne connaît pas le dépôt : la commande est annulée
        self.assertEqual(Order.objects.get(pk=orders[0].pk).status, 'annulee')

    def test_montant_different_bloque_pour_la_finance(self):
        v = Variant.objects.filter(product__shop_id='s1', qty__gt=1).first()
        o = S.place_orders([(v.id, 1)], {'name': 'R', 'phone': '+243 81 222 3344', 'commune': 'Gombe', 'addr': 'a'}, 'mobile', 'M-Pesa')[0]
        o.refresh_from_db()
        self.pawapay.ops[o.payment_id]['amount'] = '1'
        payments.refresh(o.payment, force=True)
        o.refresh_from_db()
        self.assertFalse(o.paid)
        self.assertTrue(AuditLog.objects.filter(action='Montant pawaPay à vérifier').exists())


class SmsTests(BnbTestCase):
    def test_file_d_attente_reprises_et_secours(self):
        calls = []

        def flaky(ch, prov, to, text):
            calls.append(prov)
            if prov == 'africastalking':
                raise RuntimeError('panne')
            return 'OK-1'
        with override_settings(NOTIFY_SYNC=False, SMS_FALLBACK='twilio'), mock.patch('bnb.notify._via', side_effect=flaky):
            n = notify.send('+243 81 234 5678', 'BNB : test file')
            self.assertEqual(n.status, 'attente')
            notify.process_queue()
            n.refresh_from_db()
        self.assertEqual((n.status, n.provider, calls), ('envoye', 'twilio', ['africastalking', 'twilio']))  # fournisseur de secours

        with override_settings(NOTIFY_SYNC=False), mock.patch('bnb.notify._via', side_effect=RuntimeError('réseau')):
            n = notify.send('+243 81 234 5678', 'BNB : test échec')
            notify.process_queue()
            n.refresh_from_db()
            self.assertEqual((n.status, n.tries), ('attente', 1))
            for _ in range(5):
                Notice.objects.filter(pk=n.pk).update(next_try=timezone.now())
                notify.process_queue()
            n.refresh_from_db()
        self.assertEqual(n.status, 'echec')

    @override_settings(SMS_PROVIDER='')
    def test_sans_fournisseur_rien_n_est_simule(self):
        n = notify.send('+243 81 234 5678', 'BNB : test')
        self.assertEqual(n.status, 'attente')
        self.assertIn('Aucun fournisseur', n.error)
        n = notify.send('+243 81 234 5678', 'BNB : code 123456', secret='123456')
        self.assertEqual(n.status, 'echec')
        self.assertNotIn('123456', n.text)


class LivraisonTests(BnbTestCase):
    def cod_order(self, phone='+243 81 333 4455'):
        v = Variant.objects.filter(product__shop_id='s1', qty__gt=2).first()
        o = S.place_orders([(v.id, 1)], {'name': 'Client Cash', 'phone': phone, 'commune': 'Lemba', 'addr': 'Av. 2'}, 'livraison')[0]
        return S.order_step(o, 'confirmee')

    def test_frais_de_livraison(self):
        c = PlatformConfig.get()
        s = Shop.objects.get(pk='s1')
        near, km = delivery.fee(s, s.commune)
        far, km2 = delivery.fee(s, 'Maluku')
        self.assertTrue(c.delivery_min <= near <= far <= c.delivery_max)
        self.assertEqual(far % Decimal('0.5'), 0)
        bulky, _ = delivery.fee(s, s.commune, bulky=True)
        self.assertEqual(bulky, near + c.delivery_bulky)
        r = self.client.get('/commande/frais/', {'commune': 'Lemba'})
        self.assertEqual(r.status_code, 200)

    def test_especes_plafond_remise_et_gains(self):
        from bnb.models import Agent
        o = self.cod_order()
        self.assertTrue(o.delivery_fee > 0)
        a = Agent.objects.filter(owner='bnb', status='actif').first()
        Order.objects.filter(pk=o.pk).update(agent=a, liv='enroute', taken_at=timezone.now())
        o.refresh_from_db()
        delivery.send_handover_code(o)
        code = self.sms.code(o.customer_phone)
        with self.assertRaisesMessage(S.BnbError, 'encaissé'):
            S.agent_validate(a, o, False, code)
        S.agent_validate(a, o, True, code)
        o.refresh_from_db()
        gain = (o.delivery_fee * PlatformConfig.get().agent_share / 100).quantize(Decimal('0.01'))
        self.assertEqual(o.agent_gain, gain)
        self.assertEqual(delivery.cash_held(a), o.total)  # espèces des articles à remettre à la boutique
        self.assertEqual(delivery.earnings(a), gain - o.delivery_fee)  # il garde les frais : la part de BNB est déduite
        # au-delà du plafond, plus de commandes en espèces pour ce livreur
        PlatformConfig.objects.update(cod_cap=Decimal('1'))
        from django.core.cache import cache
        cache.delete('bnb_cfg')
        self.assertFalse(delivery.can_take_cash(a))
        # la boutique confirme la remise de l'argent
        self.owner()
        self.assertContains(self.client.get('/boutique/livreurs/'), o.num)
        self.client.post('/boutique/livreurs/', {'act': 'cash', 'id': o.id})
        self.assertEqual(delivery.cash_held(a), 0)
        self.assertTrue(delivery.can_take_cash(a))

    def test_versement_des_gains_du_livreur(self):
        from bnb.models import Agent
        a = Agent.objects.filter(owner='bnb', status='actif').first()
        AgentEntry.objects.create(agent=a, kind='gain', amount=Decimal('12.40'), label='test')
        with self.assertRaisesMessage(S.BnbError, 'numéro Mobile Money'):
            delivery.pay_agent(a)
        delivery.set_pay_number(a, '099 555 0001', 'Airtel Money')
        with self.captureOnCommitCallbacks(execute=True):
            p = delivery.pay_agent(a)
        self.assertEqual(delivery.earnings(a), 0)
        self.assertEqual(self.pawapay.of('versement')[0]['amount'], '12.4')
        self.pawapay.final = 'FAILED'
        payments.refresh(p, force=True)
        self.assertEqual(delivery.earnings(a), Decimal('12.40'))  # versement échoué : montant rendu

    def test_code_de_remise_bloque_apres_5_erreurs(self):
        from bnb.models import Agent
        o = Order.objects.get(pk='o15')
        a = Agent.objects.get(pk=o.agent_id)
        Order.objects.filter(pk=o.pk).update(liv='enroute', taken_at=timezone.now())
        o.refresh_from_db()
        delivery.send_handover_code(o)
        for _ in range(5):
            with self.assertRaises(S.BnbError):
                S.agent_validate(a, Order.objects.get(pk=o.pk), True, '9999' if self.sms.code() != '9999' else '8888')
        with self.assertRaisesMessage(S.BnbError, 'Trop de codes faux'):
            S.agent_validate(a, Order.objects.get(pk=o.pk), True, self.sms.code())
        self.assertTrue(AuditLog.objects.filter(action__startswith='Code de remise bloqué').exists())


class PlanificateurTests(BnbTestCase):
    def test_remboursement_automatique_apres_le_delai(self):
        v = Variant.objects.filter(product__shop_id='s1', qty__gt=1).first()
        o = self.pay(S.place_orders([(v.id, 1)], {'name': 'R', 'phone': '+243 81 222 3344', 'commune': 'Gombe', 'addr': 'a'}, 'mobile', 'M-Pesa'))[0]
        Order.objects.filter(pk=o.pk).update(created=timezone.now() - timedelta(days=PlatformConfig.get().escrow_days + 1), liv='aucun', agent=None)
        with self.captureOnCommitCallbacks(execute=True):
            out = worker.tick(only='sequestre', force=True)
        self.assertIn('1 remboursée', out['sequestre'])
        o.refresh_from_db()
        self.assertEqual(o.status, 'annulee')
        self.assertEqual(self.pawapay.of('remboursement')[0]['depositId'], o.payment_id)
        self.assertTrue(Job.objects.get(name='sequestre').last_ok)

    def test_tache_en_echec_notee_et_alerte(self):
        with override_settings(ALERT_PHONES=['+243810000001']), mock.patch.object(worker, 'heartbeat', side_effect=RuntimeError('boum')):
            worker.JOBS[0] = ('heartbeat', 30, worker.heartbeat, None)
            for _ in range(3):
                worker.tick(only='heartbeat', force=True)
        worker.JOBS[0] = ('heartbeat', 30, worker.heartbeat, None)
        j = Job.objects.get(name='heartbeat')
        self.assertEqual(j.failures, 3)
        self.assertTrue(ErrorEvent.objects.filter(source='tâche heartbeat').exists())
        self.assertTrue(Notice.objects.filter(event='alerte', to='+243810000001').exists())

    def test_anomalies_et_purge(self):
        for i in range(25):
            Notice.objects.create(to='+243810000000', text='x', status='echec')
        out = worker.anomalies()
        self.assertIn('SMS', out)
        self.assertTrue(AuditLog.objects.filter(action='Alerte').exists())
        old = Notice.objects.create(to='+243810000000', text='vieux', status='envoye')
        Notice.objects.filter(pk=old.pk).update(created=timezone.now() - timedelta(days=200))
        worker.purge()
        self.assertFalse(Notice.objects.filter(pk=old.pk).exists())

    def test_sante_et_supervision(self):
        worker.tick(only='heartbeat', force=True)
        r = self.client.get('/api/sante/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'ok': True, 'db': True, 'worker': True})
        self.client.force_login(User.objects.get(username='243815550900'))
        self.assertContains(self.client.get('/console/supervision/'), 'heartbeat')


class StockageTests(BnbTestCase):
    @override_settings(S3_ENDPOINT='https://compte.r2.cloudflarestorage.com', S3_REGION='auto', S3_ACCESS_KEY='AKID', S3_SECRET_KEY='SECRET',
                       S3_BUCKET='photos', S3_PUBLIC_URL='https://photos.bnb.cd')
    def test_s3_signature_et_stockage(self):
        from django.core.files.base import ContentFile
        from bnb import s3
        seen = []

        class R:
            status, headers = 200, {}

            def read(self):
                return b''

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake(req, timeout=0):
            seen.append(req)
            return R()
        with mock.patch('urllib.request.urlopen', side_effect=fake):
            st = s3.S3Storage()
            name = st._save('photos/a b.jpg', ContentFile(b'\xff\xd8image', name='a.jpg'))
        req = seen[0]
        self.assertEqual(req.get_method(), 'PUT')
        self.assertEqual(req.full_url, 'https://compte.r2.cloudflarestorage.com/photos/photos/a%20b.jpg')
        auth = req.get_header('Authorization')
        self.assertTrue(auth.startswith('AWS4-HMAC-SHA256 Credential=AKID/'))
        self.assertIn('/auto/s3/aws4_request', auth)
        self.assertEqual(st.url(name), 'https://photos.bnb.cd/photos/a%20b.jpg')


class SecuriteReelleTests(BnbTestCase):
    def test_sequestre_des_cles(self):
        from bnb.management.commands import bnb_sequestre_cles as Q
        blob = Q.seal({'BNB_DOCS_KEY': 'abc'}, 'une phrase très secrète')
        self.assertNotIn(b'abc', blob)
        self.assertEqual(Q.unseal(blob, 'une phrase très secrète')['cles'], {'BNB_DOCS_KEY': 'abc'})
        from django.core.management import CommandError
        with self.assertRaises(CommandError):
            Q.unseal(blob, 'mauvaise phrase secrète')

    def test_reglages_de_production_exiges(self):
        from bnb import checks
        with override_settings(DEBUG=True, PAWAPAY_TOKEN='', SMS_PROVIDER='', DOCS_KEYS='', BACKUP_KEY='', HTTPS=False):
            p = ' '.join(checks.problems())
        for k in ('BNB_DEBUG', 'BNB_PAWAPAY_TOKEN', 'BNB_SMS_PROVIDER', 'BNB_DOCS_KEY', 'BNB_BACKUP_KEY', 'BNB_HTTPS'):
            self.assertIn(k, p)

    def test_adresse_ip_derriere_le_proxy(self):
        from django.test import RequestFactory
        from bnb import access
        r = RequestFactory().get('/', HTTP_X_FORWARDED_FOR='6.6.6.6, 41.243.1.2', REMOTE_ADDR='172.18.0.3')
        with override_settings(TRUSTED_PROXIES=1):
            self.assertEqual(access.client_ip(r), '41.243.1.2')  # l'adresse inventée par le visiteur est ignorée
        with override_settings(TRUSTED_PROXIES=0):
            self.assertEqual(access.client_ip(r), '172.18.0.3')

    def test_inactivite_et_administration_fermee(self):
        import time
        self.owner()
        s = self.client.session
        s['seen'] = int(time.time()) - 5 * 3600
        s.save()
        r = self.client.get('/boutique/tableau/')
        self.assertEqual(r.status_code, 302)  # déconnecté après 4 h sans activité
        u = User.objects.get(username='243815550900')
        self.client.force_login(u)
        self.assertEqual(self.client.get('/django-admin/').status_code, 404)

    def test_itineraire_par_le_serveur(self):
        with override_settings(ORS_KEY='cle-ors'), mock.patch('bnb.geo.route', return_value={'km': 4.2, 'min': 12.0, 'pts': [[-4.3, 15.3], [-4.31, 15.31]]}):
            r = self.client.get('/api/itineraire/', {'a': '-4.30,15.30', 'b': '-4.31,15.31'})
        self.assertEqual(r.json()['km'], 4.2)
        self.assertEqual(self.client.get('/api/itineraire/', {'a': '48.85,2.35', 'b': '-4.31,15.31'}).status_code, 400)  # hors de Kinshasa

    def test_rappel_inconnu_et_json_invalide(self):
        self.assertEqual(self.client.post('/api/pawapay/depot/', 'pas du json', content_type='application/json').status_code, 400)
        self.assertEqual(self.client.post('/api/pawapay/autre/', '{}', content_type='application/json').status_code, 404)
        self.assertEqual(self.client.get('/paiement/inconnu/etat/').status_code, 404)
        json.dumps({})


class CatalogueTests(BnbTestCase):
    def test_recherche_en_base_sans_accents_et_pages(self):
        from bnb.models import Product
        p = Product.objects.filter(published=True, blocked=False, shop_id='s1').first()
        self.assertIn(p.name.split()[0].lower()[:4], p.search_text)
        word = p.name.split()[0]
        r = self.client.get('/articles/', {'q': word.upper()})
        self.assertContains(r, p.name)
        # nouveaux articles : indexés dès leur enregistrement, recherche sans accents
        q = Product.objects.create(shop_id='s1', name='Écharpe brodée Kinoise', price=Decimal('9'), cat=p.cat)
        q.variants.create(size='Unique', color='Rouge', qty=3)
        q.refresh_from_db()
        self.assertIn('echarpe brodee kinoise', q.search_text)
        self.assertEqual(q.price_min, Decimal('9'))
        self.assertContains(self.client.get('/articles/', {'q': 'echarpe brodee'}), 'Écharpe brodée Kinoise')
        self.assertNotContains(self.client.get('/articles/', {'q': 'echarpe introuvable'}), 'Écharpe brodée Kinoise')
        for i in range(60):
            Product.objects.create(shop_id='s1', name=f'Article page {i}', price=Decimal('1'), cat=p.cat).variants.create(size='U', color='Noir', qty=1)
        import re
        r = self.client.get('/articles/', {'q': 'article page'})
        self.assertEqual(r.context['count'], 60)
        self.assertEqual(len(set(re.findall(r'Article page (\d+)', r.content.decode()))), 48)
        self.assertContains(r, 'Page suivante')
        r2 = self.client.get('/articles/', {'q': 'article page', 'page': 2})
        self.assertEqual(len(set(re.findall(r'Article page (\d+)', r2.content.decode()))), 12)


class LanguesTests(BnbTestCase):
    def test_market_livbnb_et_sms_dans_la_langue_choisie(self):
        from django.conf import settings
        self.assertContains(self.client.get('/'), 'Suivre une commande')
        self.client.post('/langue/', {'language': 'en', 'next': '/'})
        self.assertEqual(self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value, 'en')
        r = self.client.get('/')
        self.assertContains(r, 'Track an order')
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = 'sw'
        self.assertContains(self.client.get('/livbnb/'), 'Namba yako ya simu')
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = 'ln'
        self.assertContains(self.client.get('/panier/'), 'Panier na yo')
        # Espace boutique et Console : toujours en français
        self.owner()
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = 'en'
        self.assertContains(self.client.get('/boutique/tableau/'), 'Tableau de bord')
        # SMS au client dans la langue de sa commande
        v = Variant.objects.filter(product__shop_id='s1', qty__gt=1).first()
        c = self.client_class()
        c.cookies[settings.LANGUAGE_COOKIE_NAME] = 'sw'
        c.post('/panier/', {'act': 'add', 'v': v.id, 'q': 1})
        c.post('/commande/', {'name': 'Amani', 'phone': '+243 81 444 1212', 'commune': 'Gombe', 'addr': 'Av. 3', 'pay': 'livraison', 'cgv': '1'})
        o = Order.objects.get(customer_phone='+243 81 444 1212')
        self.assertEqual(o.lang, 'sw')
        self.assertIn('limepokelewa', self.sms.last('+243 81 444 1212'))
