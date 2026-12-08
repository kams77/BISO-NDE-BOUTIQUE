"""Application LivBNB 3.0 (APK déposé sur le serveur, mise à jour, jeton renouvelé), 5 photos par article, aucun lien vers un autre site."""
import json
import os
import struct
import tempfile
import time
import zipfile
from io import BytesIO, StringIO
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command

from bnb import access, apk
from bnb.models import Agent, Order, Photo, Product, Shop

from .test_bnb import BnbTestCase


def axml(package, code, name):
    """Manifeste Android binaire minimal (format AXML) : <manifest package versionCode versionName>."""
    strings = ['manifest', 'package', 'versionCode', 'versionName', package, name]
    body = b''
    offsets = []
    for s in strings:
        offsets.append(len(body))
        body += struct.pack('<H', len(s)) + s.encode('utf-16-le') + b'\0\0'
    body += b'\0' * (-len(body) % 4)
    start = 28 + 4 * len(strings)
    pool = struct.pack('<HHIIIIII', 0x0001, 28, start + len(body), len(strings), 0, 0, start, 0)
    pool += struct.pack(f'<{len(strings)}I', *offsets) + body
    none = 0xFFFFFFFF
    attrs = [(1, 4, 0x03, 4), (2, none, 0x10, code), (3, 5, 0x03, 5)]
    elem = struct.pack('<HHIII', 0x0102, 16, 16 + 20 + 20 * len(attrs), 1, none)
    elem += struct.pack('<IIHHHHHH', none, 0, 20, 20, len(attrs), 0, 0, 0)
    for nm, raw, dtype, data in attrs:
        elem += struct.pack('<IIIHBBI', none, nm, raw, 8, 0, dtype, data)
    doc = pool + elem
    return struct.pack('<HHI', 0x0003, 8, 8 + len(doc)) + doc


def apk_file(package='cd.bisondeboutique.livbnb', code=4, name='3.0.0'):
    buf = BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        z.writestr('AndroidManifest.xml', axml(package, code, name))
        z.writestr('classes.dex', b'dex\n035\0')
    f = tempfile.NamedTemporaryFile(suffix='.apk', delete=False)
    f.write(buf.getvalue())
    f.close()
    return f.name


class ApkTests(BnbTestCase):
    def tearDown(self):
        from django.core.files.storage import default_storage
        for p in (apk.APK_PATH, apk.INFO_PATH):
            if default_storage.exists(p):
                default_storage.delete(p)

    def test_version_lue_dans_le_manifeste_binaire(self):
        path = apk_file(code=7, name='3.2.1')
        try:
            with open(path, 'rb') as f:
                self.assertEqual(apk.manifest_info(f), {'package': 'cd.bisondeboutique.livbnb', 'code': 7, 'name': '3.2.1'})
        finally:
            os.unlink(path)

    def test_depot_sur_le_serveur_puis_mise_a_jour_proposee(self):
        self.assertNotIn('apk', self.ok('/api/ping/').json())
        path = apk_file()
        out = StringIO()
        try:
            call_command('bnb_livbnb_apk', path, stdout=out)
        finally:
            os.unlink(path)
        self.assertIn('LivBNB 3.0.0 (n° 4)', out.getvalue())
        d = self.ok('/api/ping/').json()
        self.assertEqual((d['apk']['code'], d['apk']['name']), (4, '3.0.0'))
        self.assertTrue(d['apk']['url'].endswith('telechargements/livbnb.apk'))
        r = self.ok('/livbnb/')
        self.assertContains(r, 'Télécharger l’application Android 3.0.0 (APK)')
        self.assertContains(r, 'id="lvupd" data-code="4"')  # bandeau affiché par l'application si sa version est plus ancienne

    def test_fichiers_refuses(self):
        bad = tempfile.NamedTemporaryFile(suffix='.apk', delete=False)
        bad.write(b'pas un zip')
        bad.close()
        other = apk_file(package='com.exemple.autre')
        try:
            with self.assertRaisesMessage(CommandError, 'pas une application Android'):
                call_command('bnb_livbnb_apk', bad.name)
            with self.assertRaisesMessage(CommandError, 'autre application'):
                call_command('bnb_livbnb_apk', other)
            with self.assertRaisesMessage(CommandError, 'introuvable'):
                call_command('bnb_livbnb_apk', '/nulle/part/livbnb.apk')
        finally:
            os.unlink(bad.name)
            os.unlink(other)
        self.assertNotIn('apk', self.ok('/api/ping/').json())


class PositionTokenTests(BnbTestCase):
    def post(self, token=None, client=None):
        h = {'HTTP_AUTHORIZATION': 'Bearer ' + token} if token is not None else {}
        return (client or self.client).post('/api/livbnb/position/', data=json.dumps({'lat': -4.32, 'lng': 15.31, 'acc': 9}),
                                            content_type='application/json', **h)

    def test_jeton_renouvele_apres_un_jour(self):
        a = Agent.objects.exclude(status='suspendu').first()
        r = self.post(access.agent_token(a))
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('token', r.json())
        with mock.patch('django.core.signing.time.time', return_value=time.time() - 2 * 86400):
            old = access.agent_token(a)
        r = self.post(old)
        self.assertEqual(r.status_code, 200)
        new = r.json()['token']
        self.assertEqual(access.agent_from_token(new), a)
        self.assertTrue(access.token_recent(new))

    def test_jeton_perime_mais_session_ouverte(self):
        a = Agent.objects.exclude(status='suspendu').first()
        self.assertEqual(self.post('n-importe-quoi').status_code, 401)
        self.client.post('/livbnb/', {'act': 'login', 'agent': a.id, 'code': a.code})
        r = self.post('n-importe-quoi')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(access.agent_from_token(r.json()['token']), a)


class PhotosTests(BnbTestCase):
    def form(self, p):
        return {'name': p.name, 'cat': p.cat, 'kind': p.kind, 'color': p.color, 'price': str(p.price), 'published': '1',
                'v_size': [v.size for v in p.variants.all()], 'v_color': [v.color for v in p.variants.all()],
                'v_qty': [str(v.qty) for v in p.variants.all()], 'v_price': ['' for v in p.variants.all()]}

    def img(self, color):
        from PIL import Image
        buf = BytesIO()
        Image.new('RGB', (400, 300), color).save(buf, 'JPEG')
        return SimpleUploadedFile(f'photo{color[0]}.jpg', buf.getvalue(), content_type='image/jpeg')

    def test_cinq_photos_au_plus_et_photo_principale(self):
        self.owner()
        p = Product.objects.get(pk='p02')
        Photo.objects.filter(product=p).delete()
        r = self.client.get(f'/boutique/articles/{p.id}/')
        self.assertContains(r, 'facultatives · 0 sur 5')
        r = self.client.post(f'/boutique/articles/{p.id}/', dict(self.form(p), photos=[self.img((i * 40, 10, 10)) for i in range(6)]), follow=True)
        self.assertEqual(p.photos.count(), 5)
        self.assertContains(r, '5 photos au plus par article : 1 photo non ajoutée')
        self.assertEqual([x.position for x in p.photos.all()], [0, 1, 2, 3, 4])
        r = self.client.get(f'/boutique/articles/{p.id}/')
        self.assertContains(r, '5 photos : c’est le maximum')
        self.assertNotContains(r, 'name="photos"')
        # la quatrième devient la photo principale, puis on retire la deuxième : positions sans trou
        ids = [x.id for x in p.photos.all()]
        self.client.post(f'/boutique/articles/{p.id}/', {'act': 'mainphoto', 'photo': ids[3]})
        self.assertEqual([x.id for x in p.photos.all()], [ids[3], ids[0], ids[1], ids[2], ids[4]])
        self.client.post(f'/boutique/articles/{p.id}/', {'act': 'delphoto', 'photo': ids[0]})
        self.assertEqual([(x.id, x.position) for x in p.photos.all()], [(ids[3], 0), (ids[1], 1), (ids[2], 2), (ids[4], 3)])
        r = self.client.get(f'/boutique/articles/{p.id}/')
        self.assertContains(r, 'Photo principale')
        self.assertContains(r, 'encore 1 au plus')

    def test_article_sans_photo_garde_son_dessin(self):
        self.owner()
        p = Product.objects.get(pk='p02')
        Photo.objects.filter(product=p).delete()
        r = self.client.post(f'/boutique/articles/{p.id}/', self.form(p), follow=True)
        self.assertContains(r, 'Article enregistré')
        self.assertTrue(Product.objects.get(pk='p02').published)

    def test_galerie_de_la_demo(self):
        p = Product.objects.get(name='Galaxy A15')
        self.assertEqual(p.photos.count(), 3)
        self.assertTrue(all(x.credit for x in p.photos.all()))
        r = self.ok(f'/a/{p.id}/')
        self.assertContains(r, 'class="thumb"', count=3)
        self.assertContains(r, 'aria-label="Photo 2 sur 3"')


class LiensExternesTests(BnbTestCase):
    def test_aucun_lien_vers_un_autre_site(self):
        import re
        r = self.ok('/a/p01/')
        self.assertContains(r, 'Wikimedia Commons')  # crédit de la photo, en texte
        self.assertNotContains(r, 'commons.wikimedia.org')
        o = Order.objects.filter(liv='proposee').first()
        Agent.objects.filter(pk=o.agent_id).update(online=True)
        s = Product.objects.get(pk='p01').shop
        pages = ['/a/p01/', f'/b/{s.id}/', '/livbnb/']
        self.owner()
        pages += ['/boutique/boost/', '/boutique/clients/', '/boutique/messages/', '/boutique/surmesure/']
        for url in pages:
            html = self.client.get(url).content.decode()
            ext = [h for h in re.findall(r'<a[^>]+href="(https?://[^"]+)"', html) if '://testserver' not in h]
            self.assertEqual(ext, [], f'{url} : liens vers d’autres sites {ext[:3]}')
        r = self.ok('/boutique/boost/')
        self.assertContains(r, 'whatsapp://send?text=')
        self.assertContains(r, 'data-share=')


class FicheArticleTests(BnbTestCase):
    def test_tous_les_details_de_la_boutique_et_de_l_article(self):
        p = Product.objects.select_related('shop').get(pk='p01')
        s = p.shop
        self.assertTrue(s.address and s.hours, 'adresse et horaires de démonstration')
        r = self.ok('/a/p01/')
        for txt in (f'Vendu par {s.name}', s.address, s.hours, 'Vérifiée par BNB', 'Paiements acceptés', 'Retrait en boutique',
                    'Articles en ligne', 'Sur BNB depuis', 'Détails de l’article', 'Disponibilité', 'Itinéraire vers la boutique',
                    'Voir la boutique', 'Autres articles chez'):
            self.assertContains(r, txt)
        self.assertContains(r, 'href="tel:+243')
        self.assertContains(r, 'href="whatsapp://send?phone=243')
        self.assertContains(r, 'href="geo:')
        self.assertContains(r, 'lmap-shop')

    def test_adresse_et_horaires_modifiables_par_la_boutique(self):
        self.owner()
        s = Shop.objects.get(pk='s1')
        data = {'name': s.name, 'phone': s.phone, 'commune': s.commune, 'desc': s.desc, 'color': s.color, 'listed': '1', 'pays': ['mobile', 'retrait'],
                'address': '  Av.   des Aviateurs 12  ', 'hours': 'Lun–ven 8 h–17 h'}
        self.client.post('/boutique/parametres/', data)
        s.refresh_from_db()
        self.assertEqual((s.address, s.hours), ('Av. des Aviateurs 12', 'Lun–ven 8 h–17 h'))
        r = self.ok(f'/b/{s.id}/')
        self.assertContains(r, 'Av. des Aviateurs 12')
        self.assertContains(r, 'Lun–ven 8 h–17 h')
        self.assertContains(r, 'Retrait et paiement en boutique')
