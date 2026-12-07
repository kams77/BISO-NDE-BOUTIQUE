"""Factures normalisées (DGI, République démocratique du Congo).

Depuis le 1er décembre 2025, un commerçant assujetti à la TVA remet une « facture normalisée » émise par un
dispositif électronique fiscal (DEF) ou un système de facturation d'entreprise (SFE) homologué par la DGI.

BNB prépare chaque facture (numéro, client, HT, TVA 16 %, TTC) et garde les références du DEF :
- mode « edef » : la boutique normalise la facture sur la plateforme e-DEF de la DGI (edef.dgirdc.cd) puis
  recopie dans BNB le code du DEF, le numéro, le compteur, le code de sécurité et le contenu du QR code ;
- mode « api » : un connecteur envoie la facture au SFE ou au DEF homologué (BNB_DEF_API_URL et BNB_DEF_API_TOKEN).
  Le format exact dépend de l'homologation obtenue auprès de la DGI : submit() est le seul endroit à compléter.
"""
import json
import urllib.request
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import constants as C
from .models import Invoice, Shop
from .utils import r2


class FiscalError(Exception):
    pass


def enabled(shop):
    return shop.tva and shop.invoice_mode in ('edef', 'api')


def split_ttc(ttc):
    ht = r2(Decimal(ttc) * 100 / (100 + C.TVA_RATE))
    return ht, r2(Decimal(ttc) - ht)


def _next_num(shop):
    year = timezone.localdate().year
    Shop.objects.select_for_update().filter(pk=shop.pk).first()  # numéros sans trou ni doublon
    n = Invoice.objects.filter(shop=shop, num__startswith=f'FAC-{year}-').count() + 1
    return f'FAC-{year}-{n:05d}'


def issue(shop, sale=None, order=None):
    """Facture d'une vente en caisse ou d'une commande livrée (boutiques assujetties à la TVA)."""
    if not enabled(shop):
        return None
    src = sale or order
    if Invoice.objects.filter(sale=sale).exists() if sale else Invoice.objects.filter(order=order).exists():
        return None
    ttc = src.total
    ht, tva = split_ttc(ttc)
    client = (sale.client if sale else order.customer_name) or 'Client comptant'
    with transaction.atomic():
        when = sale.created if sale else (order.delivered_at or timezone.now())
        inv = Invoice.objects.create(shop=shop, num=_next_num(shop), sale=sale, order=order, client=client[:160], total_ttc=ttc,
                                     total_ht=ht, tva=tva, created=when)
    if shop.invoice_mode == 'api':
        try:
            submit(inv)
        except FiscalError as e:
            Invoice.objects.filter(pk=inv.pk).update(error=str(e)[:300])
    return inv


def lines(inv):
    src = inv.sale or inv.order
    return list(src.items.all()) if src else []


def payload(inv):
    """Données de la facture, prêtes pour un DEF ou un SFE."""
    shop = inv.shop
    return {
        'numero': inv.num, 'date': timezone.localtime(inv.created).isoformat(), 'vendeur': {'nom': shop.name, 'nif': shop.nif, 'commune': shop.commune},
        'client': {'nom': inv.client, 'nif': inv.client_nif},
        'lignes': [{'designation': f'{i.name} {i.size}'.strip(), 'quantite': i.qty, 'prix_unitaire_ttc': str(i.unit_price),
                    'total_ttc': str(i.unit_price * i.qty), 'taxe': f'TVA {C.TVA_RATE} %'} for i in lines(inv)],
        'total_ht': str(inv.total_ht), 'tva': str(inv.tva), 'total_ttc': str(inv.total_ttc), 'devise': 'USD',
    }


def submit(inv):
    """Envoi automatique au connecteur homologué. Sans BNB_DEF_API_URL, la facture reste « à normaliser »."""
    url, token = getattr(settings, 'DEF_API_URL', ''), getattr(settings, 'DEF_API_TOKEN', '')
    if not url:
        raise FiscalError('Connecteur DEF non configuré (BNB_DEF_API_URL) : normalisez la facture sur e-DEF puis saisissez ses références.')
    req = urllib.request.Request(url, data=json.dumps(payload(inv)).encode(), method='POST',
                                 headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {token}'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read() or b'{}')
    except Exception as e:
        raise FiscalError(f'Connecteur DEF injoignable : {e}')
    normalize(inv, {'def_code': data.get('code_def', ''), 'def_num': data.get('numero', ''), 'def_counter': data.get('compteur', ''),
                    'def_sig': data.get('code_securite', ''), 'def_qr': data.get('qr', '')}, None)


def normalize(inv, data, user):
    if inv.status == 'annulee':
        raise FiscalError('Cette facture est annulée.')
    f = {k: (data.get(k) or '').strip() for k in ('def_code', 'def_num', 'def_counter', 'def_sig', 'def_qr')}
    if not f['def_num'] or not (f['def_code'] or f['def_sig']):
        raise FiscalError('Saisissez au moins le numéro de la facture normalisée et le code du DEF ou le code de sécurité.')
    for k, v in f.items():
        setattr(inv, k, v[:500] if k == 'def_qr' else v[:200])
    inv.client_nif = (data.get('client_nif') or inv.client_nif or '').strip()[:40]
    inv.status, inv.def_at, inv.error = 'normalisee', timezone.now(), ''
    inv.normalized_by = user.label if user else 'Connecteur DEF'
    inv.save()
    return inv


def cancel(inv, user, note=''):
    inv.status, inv.error = 'annulee', (note or 'Annulée')[:300]
    inv.normalized_by = user.label if user else ''
    inv.save(update_fields=['status', 'error', 'normalized_by'])


def qr_svg(text, size=120):
    """QR code en SVG (bibliothèque reportlab), pour la facture imprimée."""
    if not text:
        return ''
    from reportlab.graphics import renderSVG
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing
    w = QrCodeWidget(text)
    x0, y0, x1, y1 = w.getBounds()
    d = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
    d.add(w)
    svg = renderSVG.drawToString(d)
    return svg[svg.index('<svg'):]
