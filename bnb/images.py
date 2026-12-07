"""Photos des articles : vérifiées et réenregistrées par le serveur.

Chaque fichier envoyé est ouvert avec Pillow : un fichier qui n'est pas une vraie image est refusé (pas de page HTML
ou de script déguisé en photo). L'image est redressée, débarrassée de ses métadonnées (position GPS du téléphone…),
réduite à 1 600 px et enregistrée en JPEG, avec une vignette de 480 px pour les listes : les pages restent légères
sur une petite connexion."""
from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 40_000_000  # au-delà : image piégée ou démesurée
MAX_SIDE, THUMB_SIDE = 1600, 480
MAX_BYTES = 12 * 1024 * 1024


class BadImage(ValueError):
    pass


def _jpeg(im, side, quality):
    im = im.copy()
    im.thumbnail((side, side), Image.LANCZOS)
    buf = BytesIO()
    im.save(buf, 'JPEG', quality=quality, optimize=True, progressive=True)
    return buf.getvalue()


def process(upload):
    """Renvoie (photo, vignette) en ContentFile JPEG, ou lève BadImage."""
    if upload.size > MAX_BYTES:
        raise BadImage('Photo trop lourde : 12 Mo au plus.')
    try:
        Image.open(upload).verify()
        upload.seek(0)
        im = Image.open(upload)
        im = ImageOps.exif_transpose(im)
        if im.mode in ('RGBA', 'LA', 'P'):
            im = im.convert('RGBA')
            bg = Image.new('RGB', im.size, (255, 255, 255))
            bg.paste(im, mask=im.split()[-1])
            im = bg
        else:
            im = im.convert('RGB')
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise BadImage('Photo refusée : image démesurée.')
    except Exception:
        raise BadImage('Photo refusée : ce fichier n’est pas une image JPG, PNG ou WebP valide.')
    return ContentFile(_jpeg(im, MAX_SIDE, 82), name='photo.jpg'), ContentFile(_jpeg(im, THUMB_SIDE, 74), name='photo.jpg')
