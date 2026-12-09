"""Sauvegardes chiffrées (AES-256-GCM, clé BNB_BACKUP_KEY) et copie hors du serveur (BNB_S3_BACKUP_BUCKET).

Format d'un fichier .bnbk : « BNBBK1 » + nonce (12 octets) + contenu chiffré + étiquette d'authenticité (16 octets).
Le chiffrement se fait par blocs : une sauvegarde de plusieurs gigaoctets ne passe jamais entière en mémoire.
Sans la clé, la sauvegarde est illisible : gardez une copie de BNB_BACKUP_KEY hors du serveur (bnb_sequestre_cles)."""
import base64
import os

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from django.conf import settings

MAGIC = b'BNBBK1'
CHUNK = 1024 * 1024


class BackupError(Exception):
    pass


def key():
    k = getattr(settings, 'BACKUP_KEY', '')
    if not k:
        raise BackupError('BNB_BACKUP_KEY absente : créez-la avec « python manage.py bnb_cle_documents --sauvegarde ».')
    raw = base64.urlsafe_b64decode(k + '=' * (-len(k) % 4))
    if len(raw) != 32:
        raise BackupError('BNB_BACKUP_KEY invalide (32 octets en base64 attendus).')
    return raw


def encrypt_file(src, dst, k=None):
    k = k or key()
    nonce = os.urandom(12)
    enc = Cipher(algorithms.AES(k), modes.GCM(nonce)).encryptor()
    enc.authenticate_additional_data(MAGIC)
    with open(src, 'rb') as fi, open(dst, 'wb') as fo:
        fo.write(MAGIC + nonce)
        while True:
            b = fi.read(CHUNK)
            if not b:
                break
            fo.write(enc.update(b))
        fo.write(enc.finalize() + enc.tag)
    return dst


def decrypt_file(src, dst, k=None):
    k = k or key()
    size = os.path.getsize(src)
    with open(src, 'rb') as fi:
        if fi.read(len(MAGIC)) != MAGIC:
            raise BackupError('Ce fichier n’est pas une sauvegarde chiffrée BNB.')
        nonce = fi.read(12)
        fi.seek(size - 16)
        tag = fi.read(16)
        fi.seek(len(MAGIC) + 12)
        left = size - len(MAGIC) - 12 - 16
        dec = Cipher(algorithms.AES(k), modes.GCM(nonce, tag)).decryptor()
        dec.authenticate_additional_data(MAGIC)
        with open(dst, 'wb') as fo:
            while left > 0:
                b = fi.read(min(CHUNK, left))
                left -= len(b)
                fo.write(dec.update(b))
            try:
                fo.write(dec.finalize())
            except Exception as e:
                raise BackupError('Clé incorrecte ou sauvegarde altérée : déchiffrement refusé.') from e
    return dst


def offsite(path):
    """Copie la sauvegarde chiffrée sur le stockage hors du serveur ; renvoie la clé de l'objet, ou '' sans stockage."""
    bucket = getattr(settings, 'S3_BACKUP_BUCKET', '')
    if not bucket:
        return ''
    from . import s3
    name = 'sauvegardes/' + os.path.basename(path)
    s3.put_file(bucket, name, path)
    return name
