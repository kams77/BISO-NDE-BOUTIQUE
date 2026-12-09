"""Stockage objet compatible S3 (Cloudflare R2, Backblaze B2, Wasabi, AWS S3…) sans dépendance externe.

- Photos des articles : BNB_S3_BUCKET (+ BNB_S3_PUBLIC_DOMAIN pour les servir) → S3Storage, stockage par défaut de Django.
- Sauvegardes chiffrées : BNB_S3_BACKUP_BUCKET (privé) → put_file().
Identifiants : BNB_S3_ENDPOINT (ex. https://<compte>.r2.cloudflarestorage.com), BNB_S3_REGION (auto pour R2),
BNB_S3_ACCESS_KEY, BNB_S3_SECRET_KEY. Signature AWS Signature Version 4, adresses « path-style »."""
import datetime
import hashlib
import hmac
import mimetypes
import urllib.error
import urllib.request
from urllib.parse import quote, urlparse

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible


class S3Error(Exception):
    pass


def _endpoint():
    e = (settings.S3_ENDPOINT or '').rstrip('/')
    return e or f'https://s3.{settings.S3_REGION}.amazonaws.com'


def _hmac(key, msg):
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def signed_request(method, bucket, key, body=b'', headers=None, length=None, now=None):
    """Requête signée (SigV4). body : octets, ou fichier ouvert (alors length obligatoire, contenu non signé)."""
    ep = urlparse(_endpoint())
    path = '/' + quote(bucket, safe='') + ('/' + quote(key, safe='/-_.~') if key else '')
    now = now or datetime.datetime.now(datetime.timezone.utc)
    amz, day = now.strftime('%Y%m%dT%H%M%SZ'), now.strftime('%Y%m%d')
    payload = hashlib.sha256(body).hexdigest() if isinstance(body, (bytes, bytearray)) else 'UNSIGNED-PAYLOAD'
    h = {'host': ep.netloc, 'x-amz-date': amz, 'x-amz-content-sha256': payload}
    for k, v in (headers or {}).items():
        h[k.lower()] = str(v)
    signed = ';'.join(sorted(h))
    canonical = '\n'.join([method, path, '', ''.join(f'{k}:{h[k].strip()}\n' for k in sorted(h)), signed, payload])
    region = settings.S3_REGION or 'auto'
    scope = f'{day}/{region}/s3/aws4_request'
    to_sign = '\n'.join(['AWS4-HMAC-SHA256', amz, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    k = _hmac(_hmac(_hmac(_hmac(('AWS4' + settings.S3_SECRET_KEY).encode(), day), region), 's3'), 'aws4_request')
    sig = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
    h['authorization'] = f'AWS4-HMAC-SHA256 Credential={settings.S3_ACCESS_KEY}/{scope}, SignedHeaders={signed}, Signature={sig}'
    if length is not None:
        h['content-length'] = str(length)
    h.pop('host')
    req = urllib.request.Request(f'{ep.scheme}://{ep.netloc}{path}', data=body if method in ('PUT', 'POST') else None, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read() or b''
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise S3Error(f'Stockage injoignable : {e}') from e


def put_file(bucket, key, path, content_type='application/octet-stream'):
    """Envoie un fichier (sauvegarde) sans le charger en mémoire."""
    import os
    size = os.path.getsize(path)
    with open(path, 'rb') as f:
        code, _h, body = signed_request('PUT', bucket, key, f, {'content-type': content_type}, length=size)
    if code not in (200, 201):
        raise S3Error(f'Envoi refusé ({code}) : {body[:200]!r}')
    return size


@deconstructible
class S3Storage(Storage):
    """Photos des articles sur un stockage objet ; servies par BNB_S3_PUBLIC_DOMAIN (lecture publique du compartiment)."""

    def __init__(self, **kw):
        self.bucket = kw.get('bucket') or settings.S3_BUCKET
        self.public = (kw.get('public') or getattr(settings, 'S3_PUBLIC_URL', '') or '').rstrip('/')

    def _save(self, name, content):
        name = name.replace('\\', '/')
        content.seek(0)
        data = content.read()
        ctype = getattr(content, 'content_type', None) or mimetypes.guess_type(name)[0] or 'application/octet-stream'
        code, _h, body = signed_request('PUT', self.bucket, name, data, {'content-type': ctype, 'cache-control': 'public, max-age=604800'})
        if code not in (200, 201):
            raise S3Error(f'Envoi de {name} refusé ({code}) : {body[:200]!r}')
        return name

    def _open(self, name, mode='rb'):
        code, _h, body = signed_request('GET', self.bucket, name)
        if code != 200:
            raise FileNotFoundError(name)
        return ContentFile(body, name=name)

    def _head(self, name):
        code, h, _b = signed_request('HEAD', self.bucket, name)
        return code, {k.lower(): v for k, v in h.items()}

    def exists(self, name):
        return self._head(name)[0] == 200

    def delete(self, name):
        signed_request('DELETE', self.bucket, name)

    def size(self, name):
        code, h = self._head(name)
        if code != 200:
            raise FileNotFoundError(name)
        return int(h.get('content-length', 0))

    def url(self, name):
        base = self.public or f'{_endpoint()}/{self.bucket}'
        return f'{base}/{quote(name, safe="/-_.~")}'
