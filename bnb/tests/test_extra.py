"""Tests des écrans repris de l'ancienne version et des alertes SMS / WhatsApp."""
from decimal import Decimal

from bnb import commerce as K
from bnb import notify
from bnb import services as S
from bnb.models import (Boost, DemoRequest, Dispute, Message, Notice, Order, Product, PurchaseOrder, Quote, Recovery, Report, Review, Sale,
                        Shop, Supplier, Tailoring, Variant, WalletEntry)

from .test_bnb import BnbTestCase

SUPER = '+243 81 555 0900'


class ShopModulesTests(BnbTestCase):
    def test_pages_des_nouveaux_modules(self):
        self.owner()  # Maison Elamba, forfait Pro
        for m, txt in [('clients', 'Clients'), ('messages', 'Messages clients'), ('avis', 'Avis clients'), ('boost', 'Partage et boost'),
                       ('rapports', 'Panier moyen')]:
            self.assertContains(self.ok(f'/boutique/{m}/'), txt)
        self.assertEqual(self.ok('/boutique/rapports/?format=csv')['Content-Type'], 'text/csv; charset=utf-8')
        # devis et sur mesure : réservés aux types concernés
        self.assertRedirects(self.client.get('/boutique/devis/'), '/boutique/tableau/', fetch_redirect_response=False)
        self.owner('+243 81 555 0606', 's6')  # quincaillerie
        for m, txt in [('devis', 'DV-0318'), ('appro', 'BC-2041'), ('gros', 'Prix de gros')]:
            self.assertContains(self.ok(f'/boutique/{m}/'), txt)
        self.owner('+243 82 555 0202', 's2')  # atelier
        self.assertContains(self.ok('/boutique/surmesure/'), 'Robe de cérémonie en wax')

    def test_devis_converti_en_vente(self):
        self.owner('+243 81 555 0606', 's6')
        v = Variant.objects.filter(product__shop_id='s6', qty__gte=5).first()
        q0 = v.qty
        r = self.client.post('/boutique/devis/', {'act': 'create', 'client': 'Chantier Test', 'phone': '+243 81 000 1111', 'remise': '10', 'days': '15',
                                                  'v_1': v.id, 'q_1': '3', 'p_1': '20'})
        q = Quote.objects.get(client='Chantier Test')
        self.assertRedirects(r, f'/boutique/devis/?id={q.id}', fetch_redirect_response=False)
        self.assertEqual((q.sub, q.discount, q.total), (Decimal('60.00'), Decimal('6.00'), Decimal('54.00')))
        self.assertContains(self.ok(f'/boutique/devis/?id={q.id}&imprimer=1'), q.num)
        self.client.post('/boutique/devis/', {'act': 'accepte', 'id': q.id})
        self.client.post('/boutique/devis/', {'act': 'convert', 'id': q.id, 'pay': 'especes'})
        q.refresh_from_db()
        v.refresh_from_db()
        self.assertEqual((q.status, v.qty, q.sale.total), ('converti', q0 - 3, Decimal('54.00')))
        with self.assertRaises(S.BnbError):
            K.quote_convert(q, 'especes')

    def test_bon_de_commande_receptionne(self):
        self.owner('+243 81 555 0606', 's6')
        self.client.post('/boutique/appro/', {'act': 'supplier', 'name': 'Quincaillerie Test', 'phone': '+243 81 000 2222', 'commune': 'Limete', 'delay': '3'})
        sup = Supplier.objects.get(name='Quincaillerie Test')
        v = Variant.objects.filter(product__shop_id='s6').first()
        q0 = v.qty
        self.client.post('/boutique/appro/', {'act': 'po', 'supplier': sup.id, 'v_1': v.id, 'q_1': '12', 'k_1': '4.5'})
        po = PurchaseOrder.objects.get(supplier=sup)
        self.assertEqual(po.total, Decimal('54.00'))
        ln = po.lines.get()
        self.client.post('/boutique/appro/', {'act': 'receive', 'id': po.id, f'r_{ln.pk}': '10'})
        po.refresh_from_db()
        v.refresh_from_db()
        self.assertEqual((po.status, v.qty, v.cost), ('recu', q0 + 10, Decimal('4.50')))

    def test_sur_mesure_jusqu_a_la_remise(self):
        self.owner('+243 82 555 0202', 's2')
        self.client.post('/boutique/surmesure/', {'act': 'save', 'client': 'Nadège T.', 'phone': '+243 81 000 3333', 'garment': 'Robe test', 'price': '50',
                                                  'deposit': '20', 'due': '2027-01-15', 'm_poitrine': '90', 'm_taille': '70'})
        t = Tailoring.objects.get(client='Nadège T.')
        self.assertEqual((t.balance, t.measures['poitrine'], t.status), (Decimal('30.00'), 90, 'mesures'))
        n = Sale.objects.filter(shop_id='s2').count()
        for _ in range(3):
            self.client.post('/boutique/surmesure/', {'act': 'next', 'id': t.id, 'pay': 'mobile'})
        t.refresh_from_db()
        self.assertEqual(t.status, 'livree')
        self.assertEqual(Sale.objects.filter(shop_id='s2').count(), n + 1)
        with self.assertRaises(S.BnbError):
            K.tailoring_save(Shop.objects.get(pk='s2'), {'client': 'X', 'garment': 'Y', 'price': '10', 'deposit': '20'})

    def test_prix_de_gros(self):
        self.owner('+243 81 555 0606', 's6')
        p = Product.objects.filter(shop_id='s6').first()
        self.client.post('/boutique/gros/', {'id': p.id, 'gros_min': '20', 'gros_price': str(p.price - 1)})
        p.refresh_from_db()
        self.assertEqual(p.gros_min, 20)
        self.client.post('/boutique/gros/', {'id': p.id, 'gros_min': '20', 'gros_price': str(p.price + 5)})
        p.refresh_from_db()
        self.assertEqual(p.gros_price, p.price - 1, 'prix de gros supérieur au prix normal refusé')


class MarketRelationTests(BnbTestCase):
    def test_question_reponse_et_alerte(self):
        p = Product.objects.get(pk='p01')
        self.client.post(f'/a/{p.id}/question/', {'name': 'Aline T.', 'phone': '+243 81 444 5566', 'text': 'Existe-t-elle en bleu ?'})
        m = Message.objects.get(cname='Aline T.')
        self.assertTrue(Notice.objects.filter(event='question', to='+243815550101').exists())
        self.owner()
        self.assertContains(self.ok('/boutique/messages/'), 'Existe-t-elle en bleu')
        self.client.post('/boutique/messages/', {'t': m.thread, 'text': 'Oui, en M et L.'})
        self.assertTrue(Message.objects.filter(thread=m.thread, sender='shop').exists())
        self.assertTrue(Notice.objects.filter(event='reply', to='+243814445566', status='envoye').exists())
        c = self.client_class()
        self.assertContains(self.track_as('+243 81 444 5566', c).get('/suivi/'), 'Oui, en M et L.')

    def test_limite_des_formulaires_publics(self):
        p = Product.objects.get(pk='p01')
        for i in range(8):
            self.client.post(f'/a/{p.id}/question/', {'name': 'Spam', 'phone': '+243 81 444 0000', 'text': f'Question {i} ?'})
        self.assertEqual(Message.objects.filter(cname='Spam').count(), 6)

    def test_avis_verifie(self):
        o = Order.objects.get(pk='o05')  # livrée, Daniel N.
        Review.objects.filter(order=o).delete()
        self.track_as(o.customer_phone).get('/suivi/')
        self.client.post(f'/suivi/{o.id}/avis/', {'stars': '4', 'text': 'Bon tissu, livraison rapide.'})
        r = Review.objects.get(order=o)
        self.assertEqual(r.stars, 4)
        self.client.post(f'/suivi/{o.id}/avis/', {'stars': '1', 'text': 'Deuxième avis'})
        self.assertEqual(Review.objects.filter(order=o).count(), 1)
        pid = o.items.first().product_id
        self.assertContains(self.ok(f'/a/{pid}/'), 'Bon tissu, livraison rapide.')
        # un autre téléphone ne peut pas noter la commande
        c = self.client_class()
        self.track_as('+243 81 999 9999', c).get('/suivi/')
        o2 = Order.objects.get(pk='o01')
        Review.objects.filter(order=o2).delete()
        c.post(f'/suivi/{o2.id}/avis/', {'stars': '5'})
        self.assertFalse(Review.objects.filter(order=o2).exists())

    def test_litige_rembourse_puis_recupere(self):
        v = Variant.objects.filter(product__shop_id='s1', qty__gte=2).first()
        o = S.place_orders([(v.id, 1)], {'name': 'Kevin L.', 'phone': '+243 81 777 1234', 'commune': 'Gombe'}, 'retrait')[0]
        for st in ('confirmee', 'expediee', 'livree'):
            o = S.order_step(o, st)
        self.track_as('+243 81 777 1234').get('/suivi/')
        self.client.post(f'/suivi/{o.id}/reclamation/', {'reason': 'Article endommagé', 'text': 'La couture est déchirée à la livraison.'})
        d = Dispute.objects.get(order=o)
        self.client.force_login(self.user(SUPER))
        self.assertContains(self.ok('/console/litiges/'), o.num)
        self.client.post('/console/litiges/', {'id': d.id, 'resolution': 'rembourse', 'refund': str(o.total), 'note': 'Article abîmé : remboursement.'})
        d.refresh_from_db()
        rec = Recovery.objects.get(dispute=d)
        self.assertEqual((d.status, d.resolution), ('resolu', 'rembourse'))
        self.assertEqual(rec.amount, (o.total * (100 - o.rate) / 100).quantize(Decimal('0.01')))
        self.assertTrue(Notice.objects.filter(event='dispute_closed', to='+243817771234').exists())
        before = sum(r.recovered for r in Recovery.objects.filter(shop=o.shop))
        K.withhold_recovery(o.shop, Decimal('10'), 'TEST')
        self.assertEqual(sum(r.recovered for r in Recovery.objects.filter(shop=o.shop)) - before, Decimal('3.00'))
        self.assertTrue(WalletEntry.objects.filter(shop=o.shop, type='retenue', amount=Decimal('-3.00')).exists())

    def test_litige_avant_livraison_annule_la_commande(self):
        v = Variant.objects.filter(product__shop_id='s1', qty__gte=2).first()
        q0 = v.qty
        o = self.pay(S.place_orders([(v.id, 1)], {'name': 'Mamie K.', 'phone': '+243 81 777 4321', 'commune': 'Gombe', 'addr': 'Av. 1'}, 'mobile', 'M-Pesa'))[0]
        d = K.dispute_open(o, '+243 81 777 4321', 'Colis non reçu', 'Toujours rien après trois jours.')
        with self.captureOnCommitCallbacks(execute=True):
            K.dispute_decide(d, 'rembourse', o.amount_due, 'Colis perdu.', self.user(SUPER))
        self.assertEqual(self.pawapay.of('remboursement')[0]['depositId'], o.payment_id)  # remboursement réel du paiement
        o.refresh_from_db()
        v.refresh_from_db()
        self.assertEqual((o.status, v.qty), ('annulee', q0))
        self.assertFalse(Recovery.objects.filter(order=o).exists())

    def test_boost_demande_lance_et_sponsorise(self):
        Boost.objects.all().delete()
        self.owner()
        self.client.post('/boutique/boost/', {'act': 'request', 'target': 'p02', 'pack': 'w1', 'nets': ['facebook']})
        b = Boost.objects.get(product_id='p02')
        self.assertEqual(b.status, 'demande')
        self.client.force_login(self.user('+243 81 555 0901'))  # finance : voit sans lancer
        self.client.post('/console/boosts/', {'id': b.id, 'act': 'launch'})
        b.refresh_from_db()
        self.assertEqual(b.status, 'demande')
        self.client.force_login(self.user(SUPER))
        self.client.post('/console/boosts/', {'id': b.id, 'act': 'launch', 'note': 'Publié'})
        b.refresh_from_db()
        self.assertTrue(b.live)
        self.assertContains(self.client_class().get('/'), 'Sponsorisé')

    def test_signalement_et_blocage(self):
        p = Product.objects.get(pk='p02')
        self.client.post(f'/a/{p.id}/signaler/', {'reason': 'Contrefaçon', 'text': 'Logo copié.'})
        r = Report.objects.get(product=p, reason='Contrefaçon')
        self.client.force_login(self.user('+243 82 555 0902'))  # modération
        self.assertContains(self.ok('/console/articles/'), 'Logo copié.')
        self.client.post('/console/articles/', {'act': 'block', 'id': p.id, 'reason': 'Contrefaçon'})
        p.refresh_from_db()
        r.refresh_from_db()
        self.assertEqual((p.blocked, r.status), (True, 'traite'))
        self.assertEqual(self.client_class().get(f'/a/{p.id}/').status_code, 404)
        self.client.post('/console/articles/', {'act': 'unblock', 'id': p.id})
        p.refresh_from_db()
        self.assertFalse(p.blocked)

    def test_demande_de_demo(self):
        self.client.post('/demo/', {'name': 'Jean Test', 'phone': '+243 81 123 4567', 'country': 'CD', 'type': 'quincaillerie', 'size': '2-3'})
        d = DemoRequest.objects.get(name='Jean Test')
        self.assertEqual((d.plan, d.status), ('pro', 'nouvelle'))
        self.client.force_login(self.user('+243 99 555 0903'))  # support
        self.client.post('/console/demos/', {'id': d.id, 'status': 'contactee', 'note': 'Rappel lundi'})
        d.refresh_from_db()
        self.assertEqual(d.status, 'contactee')


class ConsoleExtraTests(BnbTestCase):
    def test_pages_console(self):
        self.client.force_login(self.user(SUPER))
        for m, txt in [('finances', 'Revenus par jour'), ('abonnements', 'Abonnements'), ('demos', 'Mireille'), ('boosts', 'Boosts'),
                       ('litiges', 'BNB-1007'), ('articles', 'Annoncé 100 % coton'), ('alertes', 'SMS et WhatsApp')]:
            self.assertContains(self.ok(f'/console/{m}/'), txt)

    def test_abonnement_prolonge(self):
        from bnb.models import Account
        self.client.force_login(self.user('+243 81 555 0901'))
        a = Account.objects.get(pk='c2')
        before = a.paid_until
        self.client.post('/console/abonnements/', {'id': a.id, 'act': 'extend'})
        a.refresh_from_db()
        self.assertGreater(a.paid_until, before)

    def test_alertes(self):
        self.assertEqual(notify.e164('081 234 56 78'), '+243812345678')
        self.assertEqual(notify.e164('+243 81 234 56 78'), '+243812345678')
        self.assertEqual(notify.e164('12'), '')
        n = notify.send('+243 81 234 56 78', 'BNB : test')
        self.assertEqual((n.status, n.to), ('envoye', '+243812345678'))
        self.assertEqual(self.sms.sent[-1], ('+243812345678', 'BNB : test'))
        v = Variant.objects.filter(product__shop_id='s1', qty__gte=2).first()
        S.place_orders([(v.id, 1)], {'name': 'Iris N.', 'phone': '+243 81 777 0001', 'commune': 'Gombe'}, 'retrait')
        self.assertTrue(Notice.objects.filter(event='order_new', to='+243817770001').exists())
        self.assertTrue(Notice.objects.filter(event='order_new', to='+243815550101', text__contains='Iris N.').exists())
        self.client.force_login(self.user(SUPER))
        self.client.post('/console/alertes/', {'act': 'test', 'phone': '+243 81 000 0000', 'text': 'Essai'})
        self.assertTrue(Notice.objects.filter(event='test', to='+243810000000').exists())


class SecuriteVitesseTests(BnbTestCase):
    def test_entetes_de_securite(self):
        r = self.ok('/')
        csp = r['Content-Security-Policy']
        self.assertIn("script-src 'self'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertNotIn('openstreetmap', csp)  # aucun serveur public gratuit : fond de carte MapTiler avec clé
        self.assertNotIn('googleapis', csp)  # polices hébergées par BNB
        self.assertNotIn('fonts.googleapis', r.content.decode())
        self.assertIn('geolocation=(self)', r['Permissions-Policy'])
        from bnb.middleware import build_csp
        with self.settings(MAP_TILES='https://api.maptiler.com/maps/streets-v2/256/{z}/{x}/{y}.png?key=abc'):
            self.assertIn('https://api.maptiler.com', build_csp())

    def test_photo_verifiee_et_allegee(self):
        from io import BytesIO
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        from bnb.models import Photo
        self.owner()
        p = Product.objects.get(pk='p02')
        base = {'name': p.name, 'cat': p.cat, 'kind': p.kind, 'color': p.color, 'price': str(p.price), 'published': '1',
                'v_size': [v.size for v in p.variants.all()], 'v_color': [v.color for v in p.variants.all()],
                'v_qty': [str(v.qty) for v in p.variants.all()], 'v_price': ['' for v in p.variants.all()]}
        Photo.objects.filter(product=p).delete()  # sans la photo de démonstration : la nouvelle devient la première
        n = 0
        fake = SimpleUploadedFile('piege.html', b'<script>alert(1)</script>', content_type='image/png')
        self.client.post(f'/boutique/articles/{p.id}/', dict(base, photos=fake))
        self.assertEqual(Photo.objects.filter(product=p).count(), n, 'fichier qui n’est pas une image refusé')
        buf = BytesIO()
        Image.new('RGB', (3000, 2000), (200, 30, 30)).save(buf, 'PNG')
        real = SimpleUploadedFile('photo.png', buf.getvalue(), content_type='image/png')
        self.client.post(f'/boutique/articles/{p.id}/', dict(base, photos=real))
        ph = Photo.objects.filter(product=p).order_by('-id').first()
        self.assertTrue(ph.image.name.endswith('.jpg') and ph.thumb.name.endswith('.jpg'))
        with ph.image.open('rb') as f:
            self.assertEqual(max(Image.open(f).size), 1600)
        with ph.thumb.open('rb') as f:
            self.assertEqual(max(Image.open(f).size), 480)
        self.assertIn(ph.thumb.url, self.client_class().get('/b/s1/').content.decode())

    def test_suivi_avec_code_quand_les_sms_sont_branches(self):
        if True:
            r = self.client.get('/suivi/', {'tel': '+243 89 555 1205'})
            self.assertContains(r, 'Code reçu')
            self.assertNotContains(r, 'BNB-1015')
            code = self.sms.last().split('code de suivi est ')[1][:6]
            r = self.client.post('/suivi/', {'tel': '+243 89 555 1205', 'code': '000000' if code != '000000' else '111111'})
            self.assertContains(r, 'Code incorrect')
            self.client.post('/suivi/', {'tel': '+243 89 555 1205', 'code': code})
            self.assertContains(self.client.get('/suivi/'), 'BNB-1015')
            # poser une question avec le numéro d'un autre ne donne pas accès à ses commandes
            c = self.client_class()
            c.post('/a/p01/question/', {'name': 'Curieux', 'phone': '+243 81 555 1201', 'text': 'Question ?'})
            self.assertNotContains(c.get('/suivi/'), 'BNB-1001')

    def test_sauvegarde(self):
        import tempfile
        import zipfile
        from pathlib import Path
        from django.core.management import call_command
        with tempfile.TemporaryDirectory() as d:
            call_command('bnb_backup', dir=d, keep=1, stdout=open('/dev/null', 'w'))
            self.assertEqual(list(Path(d).glob('bnb-*.zip')), [])  # jamais de sauvegarde en clair
            files = list(Path(d).glob('bnb-*.zip.bnbk'))
            self.assertEqual(len(files), 1)
            self.assertNotIn(b'Maison Elamba', files[0].read_bytes())
            from bnb import backup
            clear = Path(d) / 'clair.zip'
            backup.decrypt_file(files[0], clear)
            with zipfile.ZipFile(clear) as z:
                self.assertIn('base.json', z.namelist())
                self.assertIn(b'Maison Elamba', z.read('base.json'))
