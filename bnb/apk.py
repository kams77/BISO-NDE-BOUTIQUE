"""Application Android LivBNB déposée sur le serveur : version lue dans l'APK, proposée en mise à jour aux livreurs.

L'APK est rangé dans media/telechargements/livbnb.apk avec sa fiche livbnb.json (commande bnb_livbnb_apk).
L'écran LivBNB compare la version de l'application installée (versionCode) à celle du serveur et propose la mise à jour."""
import hashlib
import json
import struct
import zipfile

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils import timezone

APK_PATH = 'telechargements/livbnb.apk'
INFO_PATH = 'telechargements/livbnb.json'
PACKAGE = 'cd.bisondeboutique.livbnb'


class BadApk(ValueError):
    pass


def _string_pool(buf, off):
    """Chaînes du manifeste binaire (ResStringPool, UTF-8 ou UTF-16)."""
    _, hsize, _, count, _, flags, start, _ = struct.unpack_from('<HHIIIIII', buf, off)
    utf8 = bool(flags & 0x100)
    offsets = struct.unpack_from(f'<{count}I', buf, off + hsize)
    base, out = off + start, []
    for o in offsets:
        p = base + o
        if utf8:
            p += 2 if buf[p] & 0x80 else 1  # longueur en caractères, ignorée
            n = buf[p]
            if n & 0x80:
                n, p = ((n & 0x7F) << 8) | buf[p + 1], p + 2
            else:
                p += 1
            out.append(buf[p:p + n].decode('utf-8', 'replace'))
        else:
            n = struct.unpack_from('<H', buf, p)[0]
            p += 2
            if n & 0x8000:
                n, p = ((n & 0x7FFF) << 16) | struct.unpack_from('<H', buf, p)[0], p + 2
            out.append(buf[p:p + 2 * n].decode('utf-16-le', 'replace'))
    return out


def manifest_info(fileobj):
    """{package, code, name} lus dans AndroidManifest.xml (format binaire AXML) d'un APK."""
    try:
        with zipfile.ZipFile(fileobj) as z:
            buf = z.read('AndroidManifest.xml')
    except (zipfile.BadZipFile, KeyError) as e:
        raise BadApk('Ce fichier n’est pas une application Android (APK).') from e
    try:
        off, strings = 8, []
        while off + 8 <= len(buf):
            ctype, hsize, csize = struct.unpack_from('<HHI', buf, off)
            if ctype == 0x0001:
                strings = _string_pool(buf, off)
            elif ctype == 0x0102:  # début d'élément
                ext = off + hsize
                _, name, astart, asize, acount = struct.unpack_from('<IIHHH', buf, ext)
                if strings[name] == 'manifest':
                    info = {}
                    for i in range(acount):
                        _, aname, raw, _, _, dtype, data = struct.unpack_from('<IIIHBBI', buf, ext + astart + i * asize)
                        if dtype == 0x03:
                            val = strings[data]
                        elif raw != 0xFFFFFFFF:
                            val = strings[raw]
                        else:
                            val = data
                        info[strings[aname]] = val
                    return {'package': str(info.get('package', '')), 'code': int(info.get('versionCode', 0)),
                            'name': str(info.get('versionName', ''))}
            if csize <= 0:
                break
            off += csize
    except (struct.error, IndexError, ValueError) as e:
        raise BadApk('Manifeste de l’APK illisible.') from e
    raise BadApk('Manifeste de l’APK sans élément « manifest ».')


def install(path):
    """Dépose l'APK sur le serveur (remplace le précédent) et écrit sa fiche. Renvoie la fiche."""
    with open(path, 'rb') as f:
        data = f.read()
    with open(path, 'rb') as f:
        info = manifest_info(f)
    if not info['package'].startswith(PACKAGE):
        raise BadApk(f'APK d’une autre application ({info["package"]}) : attendu {PACKAGE}.')
    for p in (APK_PATH, INFO_PATH):
        if default_storage.exists(p):
            default_storage.delete(p)
    default_storage.save(APK_PATH, ContentFile(data))
    info.update(size=len(data), sha256=hashlib.sha256(data).hexdigest(), date=timezone.now().isoformat(timespec='seconds'))
    default_storage.save(INFO_PATH, ContentFile(json.dumps(info, ensure_ascii=False, indent=1).encode()))
    return info


def current():
    """Fiche de l'APK déposé sur le serveur, avec son adresse ; None s'il n'y en a pas."""
    if not default_storage.exists(APK_PATH):
        return None
    info = {}
    if default_storage.exists(INFO_PATH):
        try:
            with default_storage.open(INFO_PATH) as f:
                info = json.loads(f.read())
        except (OSError, ValueError):
            info = {}
    info['url'] = default_storage.url(APK_PATH)
    info.setdefault('code', 0)
    info.setdefault('name', '')
    return info
