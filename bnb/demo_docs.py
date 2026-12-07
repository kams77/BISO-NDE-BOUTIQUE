"""Documents de démonstration : spécimens fictifs, chiffrés comme de vrais documents, pour la boutique en attente de validation."""
import io
from datetime import timedelta

from django.utils import timezone

from . import documents
from .models import Shop

NOTE = 'Document fictif de démonstration BNB · sans aucune valeur'


def _pdf(title, lines):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    c.setTitle(f'{title} (spécimen)')
    c.setFont('Helvetica-Bold', 20)
    c.drawString(60, h - 90, title)
    c.setFont('Helvetica', 12)
    y = h - 130
    for ln in lines:
        c.drawString(60, y, ln)
        y -= 22
    c.setFont('Helvetica-Oblique', 10)
    c.drawString(60, 60, NOTE)
    c.saveState()
    c.translate(w / 2, h / 2)
    c.rotate(35)
    c.setFillGray(0.82)
    c.setFont('Helvetica-Bold', 90)
    c.drawCentredString(0, 0, 'SPÉCIMEN')
    c.restoreState()
    c.showPage()
    c.save()
    return buf.getvalue()


def _card(name):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new('RGB', (1000, 630), (236, 241, 248))
    d = ImageDraw.Draw(im)

    def font(size):
        for f in ('DejaVuSans-Bold.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 'arial.ttf'):
            try:
                return ImageFont.truetype(f, size)
            except OSError:
                continue
        return ImageFont.load_default()

    d.rounded_rectangle((20, 20, 980, 610), 28, outline=(60, 80, 120), width=4)
    d.text((60, 50), 'Pièce d’identité · spécimen', fill=(20, 30, 60), font=font(38))
    d.rectangle((60, 140, 300, 440), fill=(200, 210, 225))
    d.text((120, 270), 'Photo', fill=(110, 120, 140), font=font(34))
    for i, (k, v) in enumerate([('Nom', name), ('Né(e) le', '01/01/1990 (fictif)'), ('N°', '0000-DEMO-0000'), ('Ville', 'Kinshasa')]):
        d.text((340, 150 + i * 70), k, fill=(90, 100, 120), font=font(24))
        d.text((340, 178 + i * 70), v, fill=(20, 30, 60), font=font(30))
    d.text((60, 540), NOTE, fill=(150, 40, 40), font=font(24))
    over = Image.new('RGBA', im.size, (0, 0, 0, 0))
    ImageDraw.Draw(over).text((150, 230), 'SPÉCIMEN', fill=(200, 30, 30, 70), font=font(150))
    im = Image.alpha_composite(im.convert('RGBA'), over.rotate(18, center=(500, 315))).convert('RGB')
    buf = io.BytesIO()
    im.save(buf, 'JPEG', quality=85)
    return buf.getvalue()


def load():
    """Petits Bilamba (en attente) : trois pièces déclarées conformes par la modération, le NIF encore à vérifier."""
    shop = Shop.objects.filter(pk='s5').select_related('account').first()
    if not shop:
        return {}
    acct = shop.account
    now = timezone.now()
    specs = [
        ('piece', 'carte-identite-beatrice.jpg', 'jpg', _card(acct.owner or 'Béatrice L.'), 'ok'),
        ('rccm', 'rccm-petits-bilamba.pdf', 'pdf', _pdf('RCCM · Petits Bilamba', ['Registre du commerce (spécimen fictif)', 'N° CD/KIN/RCCM/00-A-00000',
                                                                               'Activité : commerce de vêtements pour enfants', 'Siège : Lemba, Kinshasa']), 'ok'),
        ('idnat', 'id-nat.pdf', 'pdf', _pdf('Identification nationale · Petits Bilamba', ['Spécimen fictif', 'N° 00-A0000-N00000X']), 'ok'),
        ('nif', 'nif-petits-bilamba.pdf', 'pdf', _pdf('Numéro d’impôt · Petits Bilamba', ['Spécimen fictif', 'NIF A0000000X']), 'attente'),
        ('devanture', 'devanture.jpg', 'jpg', _card('Devanture (photo fictive)'), 'attente'),
    ]
    n = 0
    for i, (kind, name, ext, data, status) in enumerate(specs):
        doc = documents.store(acct, shop, kind, data, ext, name, by=acct.owner)
        doc.created = now - timedelta(days=2, hours=i)
        if status == 'ok':
            doc.status, doc.reviewed_by, doc.reviewed_at = 'ok', 'Christian M.', now - timedelta(days=1)
        doc.save()
        n += 1
    documents.sync_kyc(acct)
    return {'documents chiffrés': n}
