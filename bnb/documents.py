"""Documents des établissements : dépôt chiffré, vérification par l'équipe de validation, consultation journalisée."""
import secrets

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from . import constants as C
from . import notify, vault
from .models import ShopDocument, gen_id
from .services import BnbError, audit

MAX_BYTES = C.DOC_MAX_MB * 1024 * 1024


def _err(e):
    return BnbError(str(e))


def read_upload(f):
    """Lit un fichier envoyé et vérifie sa taille et son vrai format. Renvoie (octets, extension, nom)."""
    if not f:
        raise BnbError('Choisissez un fichier.')
    if f.size > MAX_BYTES:
        raise BnbError(f'« {f.name} » dépasse {C.DOC_MAX_MB} Mo : réduisez-le (photo moins lourde ou PDF compressé).')
    data = f.read()
    if not data:
        raise BnbError(f'« {f.name} » est vide.')
    try:
        ext = vault.sniff(data)
    except vault.VaultError as e:
        raise BnbError(f'« {f.name} » : {e}')
    name = (f.name or f'document.{ext}').replace('/', '_').replace('\\', '_')[-120:]
    return data, ext, name


def store(account, shop, kind, data, ext, name, by=''):
    """Chiffre et enregistre un document déjà vérifié par read_upload. Le document précédent du même genre est remplacé."""
    if kind not in C.DOC_NAME:
        raise BnbError('Genre de document inconnu.')
    scope_shop = shop if C.DOC_SCOPE[kind] == 'etab' else None
    if C.DOC_SCOPE[kind] == 'etab' and not shop:
        raise BnbError('Choisissez l’établissement concerné.')
    doc = ShopDocument(id=gen_id(), account=account, shop=scope_shop, kind=kind, ext=ext, size=len(data), uploaded_by=by[:160])
    doc.blob = f'{account.id}/{secrets.token_hex(16)}.bnbx'
    doc.name_enc = vault.encrypt_text(name, doc.id + ':nom')
    doc.fingerprint = vault.fingerprint(data)
    vault.write(doc.blob, vault.encrypt(data, doc.id))
    try:
        with transaction.atomic():
            if kind != 'autre':
                previous(account, scope_shop, kind).update(status='remplace')
            doc.save(force_insert=True)
            sync_kyc(account)
    except Exception:
        vault.delete(doc.blob)
        raise
    return doc


def upload(account, shop, kind, f, user=None):
    data, ext, name = read_upload(f)
    doc = store(account, shop, kind, data, ext, name, by=user.label if user else '')
    audit(user, 'Document envoyé · ' + doc.kind_name, shop.name if shop else account.name, f'{doc.format_name}, {doc.size_txt}')
    return doc


def previous(account, shop, kind):
    qs = ShopDocument.objects.filter(account=account, kind=kind).exclude(status='remplace')
    return qs.filter(shop=shop) if shop else qs.filter(shop__isnull=True)


def for_shop(shop, with_replaced=False):
    """Documents utiles à la validation d'un établissement : ceux du compte et les siens."""
    qs = ShopDocument.objects.filter(account_id=shop.account_id).filter(Q(shop__isnull=True) | Q(shop=shop))
    if not with_replaced:
        qs = qs.exclude(status='remplace')
    return qs.order_by('kind', '-created')


def checklist(shop):
    """Une ligne par genre de document : dernier document envoyé (ou rien) et ce qui est exigé."""
    docs = {}
    for d in for_shop(shop):
        docs.setdefault(d.kind, []).append(d)
    rows = []
    for k, n, sc in C.DOC_KINDS:
        rows.append({'k': k, 'n': n, 'scope': sc, 'required': k in C.KYC_DOCS, 'docs': docs.get(k, []), 'doc': (docs.get(k) or [None])[0]})
    return rows


def missing(shop):
    """Documents exigés absents ou à refaire."""
    out = []
    for r in checklist(shop):
        if r['required'] and not any(d.status in ('attente', 'ok') for d in r['docs']):
            out.append(r['n'])
    return out


def sync_kyc(account):
    """Contrôles « documents » de la modération : cochés seulement quand le document est déclaré conforme.
    Les établissements déjà actifs gardent leurs contrôles."""
    for shop in account.shops.filter(status__in=('attente', 'refusee')):
        kyc = dict(shop.kyc or {})
        for k in C.KYC_DOCS:
            kyc[k] = for_shop(shop).filter(kind=k, status='ok').exists()
        if kyc != (shop.kyc or {}):
            shop.kyc = kyc
            shop.save(update_fields=['kyc'])


def review(doc, user, ok, note=''):
    if not user or user.role not in C.DOC_REVIEW_ROLES:
        raise BnbError('Seules la modération et l’administration vérifient les documents.')
    if doc.status == 'remplace':
        raise BnbError('Ce document a été remplacé par un plus récent.')
    note = (note or '').strip()[:300]
    if not ok and not note:
        raise BnbError('Indiquez ce qui ne va pas (illisible, expiré, mauvais nom…) : la boutique reçoit ce motif.')
    with transaction.atomic():
        doc.status, doc.note = ('ok', '') if ok else ('refaire', note)
        doc.reviewed_by, doc.reviewed_at = user.label, timezone.now()
        doc.save(update_fields=['status', 'note', 'reviewed_by', 'reviewed_at'])
        sync_kyc(doc.account)
    target = doc.shop.name if doc.shop else doc.account.name
    audit(user, ('Document conforme · ' if ok else 'Document à refaire · ') + doc.kind_name, target, note)
    if not ok:
        shop = doc.shop or doc.account.shops.order_by('created').first()
        if shop:
            notify.event('doc_refaire', shop=shop, msg=doc)
    return doc


def mark_kind(shop, user, kind, on):
    """Case « document » cochée depuis la liste des contrôles : déclare conformes les documents en attente de ce genre."""
    docs = for_shop(shop).filter(kind=kind)
    if on:
        pending = docs.filter(status__in=('attente', 'ok'))
        if not pending.exists():
            raise BnbError(f'Aucun document « {C.DOC_NAME[kind]} » envoyé par la boutique : demandez-le avant de cocher ce contrôle.')
        for d in pending.filter(status='attente'):
            review(d, user, True)
    else:
        docs.filter(status='ok').update(status='attente', reviewed_by='', reviewed_at=None)
        sync_kyc(shop.account)


def open_for(doc, user, request=None):
    """Déchiffre un document pour l'équipe de validation et inscrit la consultation au journal."""
    if not user or not user.is_authenticated or not user.is_bnb or user.role not in C.DOC_VIEW_ROLES:
        raise BnbError('Documents réservés à l’équipe de validation.')
    try:
        data = vault.decrypt(vault.read(doc.blob), doc.id)
    except vault.VaultError as e:
        raise _err(e)
    ShopDocument.objects.filter(pk=doc.pk).update(views=doc.views + 1)
    ip = ''
    if request is not None:
        from .access import client_ip
        ip = client_ip(request)
    audit(user, 'Document consulté · ' + doc.kind_name, doc.shop.name if doc.shop else doc.account.name, f'{doc.format_name} {doc.id}' + (f' · {ip}' if ip else ''))
    return data


def duplicates(doc):
    """Le même fichier envoyé par un autre compte : signe possible de fraude."""
    return ShopDocument.objects.filter(fingerprint=doc.fingerprint).exclude(account_id=doc.account_id).select_related('account')


def delete(doc, user):
    if not user or user.role != 'super':
        raise BnbError('Seul le super-admin supprime un document.')
    target = doc.shop.name if doc.shop else doc.account.name
    kind = doc.kind_name
    acct = doc.account
    doc.delete()
    sync_kyc(acct)
    audit(user, 'Document supprimé · ' + kind, target, '')


def rotate(stdout=None):
    """Rechiffre avec la première clé de BNB_DOCS_KEY tous les documents chiffrés avec une ancienne clé."""
    n = 0
    for doc in ShopDocument.objects.all():
        blob = vault.read(doc.blob)
        if not vault.needs_rotation(blob):
            continue
        data = vault.decrypt(blob, doc.id)
        name = vault.decrypt_text(doc.name_enc, doc.id + ':nom')
        vault.write(doc.blob, vault.encrypt(data, doc.id))
        ShopDocument.objects.filter(pk=doc.pk).update(name_enc=vault.encrypt_text(name, doc.id + ':nom'), fingerprint=vault.fingerprint(data))
        n += 1
    return n
