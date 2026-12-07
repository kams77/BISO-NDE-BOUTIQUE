"""Rapports et exports : pages, CSV, Excel, PDF, export complet des données, résumés par SMS."""
import io
from datetime import date

from django.core.management import call_command

from bnb import reports as R
from bnb.models import AuditLog, Notice, Shop

from .test_bnb import BnbTestCase

SUPER, FIN, SUPPORT = '+243 81 555 0900', '+243 81 555 0901', '+243 99 555 0903'


def workbook(resp):
    from openpyxl import load_workbook
    return load_workbook(io.BytesIO(resp.content))


class RapportsBoutiqueTests(BnbTestCase):
    def test_tous_les_rapports_et_formats(self):
        self.owner()  # Maison Elamba, forfait Pro, trois établissements
        for k, n, _ in R.SHOP_REPORTS:
            for q in ('', '&p=7j', '&p=annee', '&etab=tous', '&p=perso&du=2026-01-01&au=2026-12-31'):
                r = self.ok(f'/boutique/rapports/?r={k}{q}')
                self.assertContains(r, n)
        r = self.ok('/boutique/rapports/?r=ventes&p=90j&format=xlsx')
        self.assertIn('spreadsheetml', r['Content-Type'])
        wb = workbook(r)
        self.assertEqual(wb.sheetnames, ['À propos', 'Ventes'])
        self.assertEqual(wb['Ventes']['A1'].value, 'Semaine')
        r = self.ok('/boutique/rapports/?r=commandes&p=annee&format=pdf')
        self.assertEqual(r['Content-Type'], 'application/pdf')
        self.assertTrue(r.content.startswith(b'%PDF'))
        r = self.ok('/boutique/rapports/?r=stock&format=csv&etab=tous')
        txt = r.content.decode('utf-8-sig')
        self.assertTrue(txt.startswith('Établissement;Article;'))
        self.assertIn('Elamba Homme', txt)

    def test_export_complet_reserve_au_proprietaire(self):
        self.owner()
        r = self.ok('/boutique/rapports/?donnees=xlsx&etab=tous')
        wb = workbook(r)
        for name in ('Articles', 'Ventes en caisse', 'Commandes', 'Clients', 'Portefeuille', 'Équipe'):
            self.assertIn(name, wb.sheetnames)
        self.assertGreater(wb['Articles'].max_row, 5)
        self.assertTrue(AuditLog.objects.filter(action='Export complet des données').exists())
        r = self.ok('/boutique/rapports/?donnees=zip')
        import zipfile
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            self.assertIn('01-articles.csv', z.namelist())
        from bnb import services as S
        s1 = Shop.objects.get(pk='s1')
        g = S.create_staff_login('Gérante Test', 'gerant', '+243 81 999 0111', 'MotDePasse2026', kind='shop', account=s1.account, shop=s1)
        self.client.force_login(g)  # gérante : pas d'export complet
        r = self.client.get('/boutique/rapports/?donnees=xlsx')
        self.assertEqual(r.status_code, 302)

    def test_forfait_essentiel_export_des_donnees_quand_meme(self):
        self.owner('+243 82 555 0202', 's2')  # Kin Wax Atelier, forfait Essentiel
        r = self.ok('/boutique/rapports/?format=pdf')
        self.assertEqual(r['Content-Type'], 'text/html; charset=utf-8')  # module non inclus : pas de rapport
        self.assertContains(self.ok('/boutique/parametres/'), 'Vos données')
        self.assertIn('spreadsheetml', self.ok('/boutique/rapports/?donnees=xlsx')['Content-Type'])

    def test_resume_par_sms(self):
        self.owner()
        self.client.post('/boutique/rapports/', {'act': 'resume', 'freq': 'jour'})
        s = Shop.objects.get(pk='s1')
        self.assertEqual(s.report_freq, 'jour')
        call_command('bnb_resumes', maintenant=True, stdout=io.StringIO())
        n = Notice.objects.filter(event='resume', to='+243815550101')
        self.assertEqual(n.count(), 1)
        self.assertIn('Maison Elamba, ventes hier', n.first().text)
        call_command('bnb_resumes', maintenant=True, stdout=io.StringIO())  # une fois par jour seulement
        self.assertEqual(Notice.objects.filter(event='resume').count(), 1)

    def test_periodes(self):
        p = R.period({'p': 'mois-1'})
        self.assertEqual(p.start.day, 1)
        self.assertEqual((p.end + __import__('datetime').timedelta(days=1)).day, 1)
        p = R.period({'p': 'perso', 'du': '2026-03-10', 'au': '2026-03-01'})
        self.assertEqual((p.start, p.end), (date(2026, 3, 1), date(2026, 3, 10)))
        self.assertEqual(R.buckets(R.period({'p': 'annee'}))[2] in ('jour', 'semaine', 'mois'), True)
        self.assertEqual(R.period({'p': 'nimporte'}).key, '30j')


class RapportsConsoleTests(BnbTestCase):
    def test_rapports_plateforme(self):
        self.client.force_login(self.user(FIN))
        for k, n, _ in R.CONSOLE_REPORTS:
            self.assertContains(self.ok(f'/console/rapports/?r={k}&p=annee'), n)
            for f in ('csv', 'xlsx', 'pdf'):
                self.assertEqual(self.ok(f'/console/rapports/?r={k}&p=annee&format={f}').status_code, 200)
        wb = workbook(self.ok('/console/rapports/?donnees=xlsx'))
        self.assertIn('Boutiques', wb.sheetnames)
        self.assertNotIn('Journal d’audit', wb.sheetnames)  # réservé au super-admin
        self.client.force_login(self.user(SUPER))
        self.assertIn('Journal d’audit', workbook(self.ok('/console/rapports/?donnees=xlsx')).sheetnames)
        self.client.force_login(self.user(SUPPORT))
        self.assertContains(self.ok('/console/rapports/'), 'réservé aux rôles')


class PhotosDemoTests(BnbTestCase):
    def test_vraies_photos_avec_credit(self):
        from bnb.models import Photo, Product
        p = Product.objects.get(pk='p01')
        ph = p.photos.first()
        self.assertIsNotNone(ph)
        self.assertTrue(ph.thumb)
        self.assertIn('Wikimedia Commons', ph.credit)
        self.assertTrue(ph.credit_url.startswith('https://commons.wikimedia.org/'))
        self.assertContains(self.ok('/a/p01/'), 'Wikimedia Commons')
        self.assertTrue(Product.objects.get(name='Galaxy A15').photos.exists())
        self.assertGreaterEqual(Photo.objects.exclude(credit='').count(), 60)
        # base déjà chargée : la commande pose les photos sans rien effacer
        Photo.objects.filter(product__in=['p01', 'p02']).delete()
        from io import StringIO
        out = StringIO()
        call_command('bnb_photos_demo', stdout=out)
        self.assertIn('2 photo(s) ajoutée(s)', out.getvalue())
        self.assertTrue(Product.objects.get(pk='p01').photos.exists())
