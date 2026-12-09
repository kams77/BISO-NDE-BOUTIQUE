"""Documents légaux des établissements : chiffrés, ouverts seulement par l'équipe de validation, journalisés."""
import io

from django.core.files.uploadedfile import SimpleUploadedFile

from bnb import documents as D
from bnb import services as S
from bnb import vault
from bnb.models import AuditLog, Notice, Shop, ShopDocument

from .test_bnb import BnbTestCase

PDF = b'%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\nRCCM CD/KIN/RCCM/TEST-SECRET\n%%EOF\n'


def jpg():
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (40, 30), (200, 30, 30)).save(buf, 'JPEG')
    return buf.getvalue()


def up(name, data, ctype='application/octet-stream'):
    return SimpleUploadedFile(name, data, content_type=ctype)


class DocumentsTests(BnbTestCase):
    def register(self, phone='+243 81 777 0101', name='Boutique Docs Test', **files):
        data = {'name': name, 'owner': 'Awa Test', 'phone': phone, 'commune': 'Ngaliema', 'type': 'detail', 'sector': 'femme',
                'plan': 'essentiel', 'pays': ['mobile'], 'password': 'MotDePasse2026', 'password2': 'MotDePasse2026'}
        data.update(files)
        return self.signup(data)

    def test_inscription_avec_documents_chiffres(self):
        r = self.register(doc_rccm=up('rccm.pdf', PDF, 'application/pdf'), doc_piece=up('carte électeur.jpg', jpg(), 'image/jpeg'))
        self.assertRedirects(r, '/boutique/', fetch_redirect_response=False)
        s = Shop.objects.get(name='Boutique Docs Test')
        docs = {d.kind: d for d in ShopDocument.objects.filter(account=s.account)}
        self.assertEqual(set(docs), {'rccm', 'piece'})
        d = docs['rccm']
        raw = vault.read(d.blob)
        self.assertTrue(raw.startswith(b'BNBX1'))
        self.assertNotIn(b'TEST-SECRET', raw)  # rien de lisible sur le disque
        self.assertNotIn('rccm', d.name_enc)
        self.assertEqual(docs['piece'].name, 'carte électeur.jpg')
        self.assertEqual(vault.decrypt(raw, d.id), PDF)
        with self.assertRaises(vault.VaultError):
            vault.decrypt(raw, docs['piece'].id)  # lié à son document : échangé, il ne se lit plus
        self.assertFalse(s.kyc.get('rccm'))  # pas encore vérifié
        # la boutique voit l'état, pas le fichier
        r = self.ok('/boutique/documents/')
        self.assertContains(r, 'Chiffrés dès l’envoi')
        self.assertContains(r, 'À vérifier')
        self.assertContains(r, 'Manquant')
        self.assertNotContains(r, '/console/documents/')
        self.assertEqual(self.client.get(f'/console/documents/{d.id}/').status_code, 403)

    def test_format_refuse_aucun_compte_cree(self):
        r = self.register(phone='+243 81 777 0102', name='Boutique Exe', doc_rccm=up('rccm.pdf', b'MZ\x90\x00 programme'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Format refusé')
        self.assertFalse(Shop.objects.filter(name='Boutique Exe').exists())

    def test_equipe_de_validation_seule(self):
        self.register(doc_rccm=up('rccm.pdf', PDF, 'application/pdf'))
        d = ShopDocument.objects.get(kind='rccm', account__name='Boutique Docs Test')
        url = f'/console/documents/{d.id}/'
        self.client.force_login(self.user('+243 99 555 0903'))  # support client
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.user('+243 82 555 0902'))  # modération
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content, PDF)
        self.assertEqual(r['Content-Type'], 'application/pdf')
        self.assertIn('no-store', r['Cache-Control'])
        self.assertTrue(AuditLog.objects.filter(action__startswith='Document consulté', target='Boutique Docs Test').exists())
        d.refresh_from_db()
        self.assertEqual(d.views, 1)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_verification_et_document_a_refaire(self):
        self.register(doc_nif=up('nif.pdf', PDF, 'application/pdf'))
        s = Shop.objects.get(name='Boutique Docs Test')
        d = ShopDocument.objects.get(account=s.account, kind='nif')
        mod = self.user('+243 82 555 0902')
        self.client.force_login(mod)
        r = self.client.get('/console/validations/?f=all')
        self.assertContains(r, 'Documents joints')
        self.assertContains(r, f'/console/documents/{d.id}/')
        self.client.post('/console/validations/', {'act': 'doc_no', 'id': s.id, 'doc': d.id, 'note': ''})
        d.refresh_from_db()
        self.assertEqual(d.status, 'attente')  # motif obligatoire
        self.client.post('/console/validations/', {'act': 'doc_no', 'id': s.id, 'doc': d.id, 'note': 'Illisible'})
        d.refresh_from_db()
        self.assertEqual((d.status, d.note), ('refaire', 'Illisible'))
        self.assertTrue(Notice.objects.filter(event='doc_refaire', to='+243817770101').exists())
        # la boutique envoie un nouveau NIF : l'ancien est remplacé
        self.client.force_login(self.user('+243 81 777 0101'))
        self.client.post('/boutique/documents/', {'kind': 'nif', 'file': up('nif2.pdf', PDF + b'v2', 'application/pdf')})
        d.refresh_from_db()
        self.assertEqual(d.status, 'remplace')
        new = ShopDocument.objects.get(account=s.account, kind='nif', status='attente')
        self.client.force_login(mod)
        self.client.post('/console/validations/', {'act': 'doc_ok', 'id': s.id, 'doc': new.id})
        s.refresh_from_db()
        self.assertTrue(s.kyc['nif'])

    def test_controle_impossible_sans_document(self):
        self.register()
        s = Shop.objects.get(name='Boutique Docs Test')
        mod = self.user('+243 82 555 0902')
        with self.assertRaises(S.BnbError):
            S.toggle_check(s, mod, 'kyc', 'rccm', True)
        S.toggle_check(s, mod, 'kyc', 'tel', True)  # le téléphone se vérifie sans document
        s.refresh_from_db()
        self.assertTrue(s.kyc['tel'])

    def test_meme_fichier_deux_comptes(self):
        self.register(doc_rccm=up('a.pdf', PDF, 'application/pdf'))
        self.client.logout()
        self.register(phone='+243 81 777 0103', name='Boutique Copie', doc_rccm=up('b.pdf', PDF, 'application/pdf'))
        d = ShopDocument.objects.get(account__name='Boutique Copie')
        self.assertEqual([x.account.name for x in D.duplicates(d)], ['Boutique Docs Test'])
        self.client.force_login(self.user('+243 82 555 0902'))
        self.assertContains(self.client.get('/console/validations/?f=all'), 'Même fichier que')

    def test_demo_et_sauvegarde(self):
        import tempfile
        import zipfile
        from pathlib import Path
        from django.core.management import call_command
        s5 = Shop.objects.get(pk='s5')
        self.assertEqual(D.for_shop(s5).count(), 5)
        self.assertEqual(D.missing(s5), [])
        self.assertTrue(s5.kyc['rccm'] and not s5.kyc['nif'])
        with tempfile.TemporaryDirectory() as tmp:
            call_command('bnb_backup', dir=tmp, keep=1, stdout=open('/dev/null', 'w'))
            from bnb import backup
            backup.decrypt_file(next(Path(tmp).glob('bnb-*.zip.bnbk')), Path(tmp) / 'clair.zip')
            with zipfile.ZipFile(Path(tmp) / 'clair.zip') as z:
                docs = [n for n in z.namelist() if n.startswith('prive/documents/')]
                self.assertGreaterEqual(len(docs), ShopDocument.objects.count())
                self.assertTrue(all(z.read(n).startswith(b'BNBX1') for n in docs))

    def test_suppression_efface_le_fichier(self):
        self.register(doc_rccm=up('rccm.pdf', PDF, 'application/pdf'))
        d = ShopDocument.objects.get(account__name='Boutique Docs Test')
        with self.assertRaises(S.BnbError):
            D.delete(d, self.user('+243 82 555 0902'))
        with self.captureOnCommitCallbacks(execute=True):
            D.delete(d, self.user('+243 81 555 0900'))
        with self.assertRaises(vault.VaultError):
            vault.read(d.blob)

    def test_cle_et_rotation(self):
        from django.test import override_settings
        self.register(doc_rccm=up('rccm.pdf', PDF, 'application/pdf'))
        d = ShopDocument.objects.get(account__name='Boutique Docs Test')
        k = vault.new_key()
        with override_settings(DOCS_KEYS=k):
            self.assertEqual(D.rotate(), ShopDocument.objects.count())
            d.refresh_from_db()
            self.assertFalse(vault.needs_rotation(vault.read(d.blob)))
            self.assertEqual(vault.decrypt(vault.read(d.blob), d.id), PDF)
            self.assertEqual(d.name, 'rccm.pdf')
        with override_settings(DOCS_KEYS=vault.new_key()):
            with self.assertRaises(vault.VaultError):
                vault.decrypt(vault.read(d.blob), d.id)  # sans la bonne clé, illisible
