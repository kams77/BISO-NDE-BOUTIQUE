"""Coffre des documents des établissements.

Chaque fichier est chiffré avec AES-256-GCM avant d'être écrit sur le disque, dans un dossier privé
(BNB_PRIVATE_ROOT, « prive/ » par défaut) qui n'est jamais servi par le site. Le chiffrement est lié à
l'identifiant du document : un fichier échangé avec celui d'un autre document ne se déchiffre pas.

Clé : BNB_DOCS_KEY (32 octets en base64, « python manage.py bnb_cle_documents » en crée une).
Plusieurs clés séparées par des virgules permettent d'en changer : la première chiffre, toutes déchiffrent.
Sans BNB_DOCS_KEY, la clé est dérivée de BNB_SECRET_KEY (acceptable pour un essai, pas pour la production) ;
elle reste utilisée pour lire les documents anciens après l'ajout de BNB_DOCS_KEY (« bnb_cle_documents --rechiffrer »).

Format d'un fichier : « BNBX1 » + empreinte de la clé (4 octets) + nonce (12 octets) + texte chiffré et étiquette.
"""
import base64
import hashlib
import hmac
import io
import os
import zipfile
from functools import lru_cache
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

MAGIC = b'BNBX1'


class VaultError(Exception):
    pass


def _b64(s):
    s = s.strip()
    return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))


def new_key():
    return base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip('=')


def derived_key():
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b'bnb-documents', info=b'cle-documents-v1').derive(settings.SECRET_KEY.encode())


@lru_cache(maxsize=4)
def _parse(raw, secret):
    keys = []
    for part in (raw or '').split(','):
        if part.strip():
            try:
                k = _b64(part)
            except Exception:
                k = b''
            if len(k) != 32:
                raise ImproperlyConfigured('BNB_DOCS_KEY : chaque clé doit faire 32 octets en base64 (python manage.py bnb_cle_documents).')
            keys.append(k)
    # la clé dérivée de BNB_SECRET_KEY reste lisible en dernier recours : passer à BNB_DOCS_KEY ne perd aucun document
    d = derived_key()
    return tuple(keys) + ((d,) if d not in keys else ())


def keys():
    return _parse(getattr(settings, 'DOCS_KEYS', ''), settings.SECRET_KEY)


def using_derived_key():
    return not (getattr(settings, 'DOCS_KEYS', '') or '').strip()


def kid(key):
    return hashlib.sha256(key).digest()[:4]


def encrypt(data, aad):
    key = keys()[0]
    nonce = os.urandom(12)
    return MAGIC + kid(key) + nonce + AESGCM(key).encrypt(nonce, data, aad.encode())


def decrypt(blob, aad):
    if not blob.startswith(MAGIC) or len(blob) < 37:
        raise VaultError('Fichier chiffré illisible.')
    k, nonce, ct = blob[5:9], blob[9:21], blob[21:]
    for key in keys():
        if kid(key) == k:
            try:
                return AESGCM(key).decrypt(nonce, ct, aad.encode())
            except Exception:
                raise VaultError('Fichier altéré ou clé incorrecte.')
    raise VaultError('La clé qui a chiffré ce document n’est pas configurée (BNB_DOCS_KEY).')


def needs_rotation(blob):
    return blob[5:9] != kid(keys()[0])


def encrypt_text(text, aad):
    return base64.urlsafe_b64encode(encrypt(text.encode(), aad)).decode()


def decrypt_text(token, aad):
    return decrypt(base64.urlsafe_b64decode(token.encode()), aad).decode()


def fingerprint(data):
    """Empreinte HMAC du contenu : repère un même document envoyé par deux comptes, sans révéler son contenu."""
    k = HKDF(algorithm=hashes.SHA256(), length=32, salt=b'bnb-documents', info=b'empreinte-v1').derive(keys()[0])
    return hmac.new(k, data, hashlib.sha256).hexdigest()


# ---------------------------------------------------------------- fichiers

def root():
    return Path(settings.PRIVATE_ROOT) / 'documents'


def _path(rel):
    base = root().resolve()
    p = (base / rel).resolve()
    if base not in p.parents:
        raise VaultError('Chemin de document invalide.')
    return p


def write(rel, blob):
    p = _path(rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix('.tmp')
    tmp.write_bytes(blob)
    os.replace(tmp, p)


def read(rel):
    try:
        return _path(rel).read_bytes()
    except FileNotFoundError:
        raise VaultError('Fichier du document introuvable sur le serveur.')


def delete(rel):
    try:
        _path(rel).unlink()
    except (FileNotFoundError, VaultError):
        pass


# ---------------------------------------------------------------- type réel du fichier (et non son extension)

FORMATS = {
    'pdf': ('application/pdf', 'PDF', True),
    'jpg': ('image/jpeg', 'Image JPG', True),
    'png': ('image/png', 'Image PNG', True),
    'webp': ('image/webp', 'Image WEBP', True),
    'heic': ('image/heic', 'Photo HEIC', False),
    'docx': ('application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'Word', False),
    'odt': ('application/vnd.oasis.opendocument.text', 'OpenDocument', False),
    'doc': ('application/msword', 'Word (ancien format)', False),
}


def sniff(data):
    """Renvoie l'extension d'après le contenu du fichier ; refuse tout autre format."""
    h = data[:16]
    if h.startswith(b'%PDF-'):
        return 'pdf'
    if h.startswith(b'\xff\xd8\xff'):
        return 'jpg'
    if h.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'png'
    if h[:4] == b'RIFF' and h[8:12] == b'WEBP':
        return 'webp'
    if h[4:8] == b'ftyp' and h[8:12] in (b'heic', b'heix', b'hevc', b'heim', b'heis', b'mif1', b'msf1'):
        return 'heic'
    if h.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'):
        return 'doc'
    if h.startswith(b'PK\x03\x04'):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = set(z.namelist())
                if 'word/document.xml' in names:
                    return 'docx'
                if 'mimetype' in names and z.read('mimetype').strip() == b'application/vnd.oasis.opendocument.text':
                    return 'odt'
        except zipfile.BadZipFile:
            pass
    raise VaultError('Format refusé : envoyez un PDF, une photo (JPG, PNG, WEBP, HEIC) ou un document Word ou ODT.')
