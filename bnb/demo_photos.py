"""Photos réelles des articles de démonstration (Wikimedia Commons, licences libres).

Les fichiers sont dans bnb/fixtures/photos ; credits.json donne l'auteur, la licence et la page d'origine de chacun,
affichés en texte sous la photo sur la fiche article. Ils ont été choisis avec tools/photos/commons.py."""
import json
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile

from . import images
from .models import Photo, Product

DIR = Path(__file__).resolve().parent / 'fixtures' / 'photos'

BY_ID = {
    'p01': 'robe-wax', 'p02': 'chemise-lin-mao', 'p03': 'jupe-crayon', 'p04': 'blazer-femme', 'p05': 'sac-cabas', 'p06': 'tshirt-brode',
    'p23': 'escarpins', 'p07': 'ensemble-pagne', 'p08': 'chemise-wax-mc', 'p09': 'pagne-wax', 'p10': 'robe-enfant-wax', 'p11': 'costume-3p',
    'p12': 'chemise-popeline', 'p13': 'mocassins', 'p14': 'pantalon-pinces', 'p15': 'veste-croisee-rouge', 'p16': 'jean-brut', 'p17': 'tshirt-uni',
    'p18': 'baskets-toile', 'p19': 'robe-ete', 'p20': 'jupe-plissee', 'p21': 'salopette-enfant', 'p22': 'tshirt-enfant', 'p24': 'chemise-wax-officier',
    'p25': 'chino', 'p26': 'polo', 'p27': 'costume-sur-mesure', 'p28': 'gilet-brode', 'p29': 'pagne-wax', 'p30': 'pagne-wax', 'p41': 'costume-3p',
    'p42': 'chemise-popeline', 'p43': 'pantalon-pinces', 'p44': 'mocassins',
    'h01': 'ciment', 'h02': 'fer-beton', 'h03': 'tole', 'h04': 'peinture-murale', 'h05': 'cable', 'h06': 'tuyau-pression', 'h07': 'marteau',
    'h08': 'perceuse', 'h09': 'vis-bois', 'h10': 'cadenas', 'h11': 'ciment', 'h12': 'brouette', 'h13': 'pointes', 'h14': 'casque', 'h15': 'ciment',
    'h16': 'peinture-glycero', 'h17': 'tuyau-evac',
}
BY_NAME = {
    'Réfrigérateur combiné 300 L': 'frigo', 'Congélateur coffre 200 L': 'congelateur', 'Machine à laver 7 kg': 'lave-linge',
    'Climatiseur split': 'clim', 'Cuisinière 4 feux avec four': 'cuisiniere', 'Micro-ondes 20 L': 'microondes', 'Ventilateur sur pied': 'ventilateur',
    'Blender 1,5 L': 'blender', 'Fer à repasser vapeur': 'fer-repasser', 'Groupe électrogène 3,5 kVA': 'groupe', 'Panneau solaire 300 W': 'solaire',
    'Onduleur 1 500 VA avec batterie': 'onduleur', 'Smartphone Spark 20': 'tecno', 'Galaxy A15': 'galaxy-a15', 'iPhone 12 reconditionné': 'iphone12',
    'Ordinateur portable 15 pouces': 'laptop', 'Smart TV LED': 'tv', 'Enceinte Bluetooth': 'enceinte', 'Écouteurs sans fil': 'ecouteurs',
}


def credits():
    f = DIR / 'credits.json'
    return json.loads(f.read_text(encoding='utf-8')) if f.exists() else {}


def credit_text(c):
    author = (c.get('author') or 'Auteur inconnu').strip()
    return f'Photo : {author[:120]} · {c.get("license", "licence libre")} · Wikimedia Commons'


# Photos supplémentaires (galerie de la fiche article) : la photo principale vient de BY_ID ou BY_NAME.
EXTRA = {
    'escarpins': ['escarpins-2', 'escarpins-3'], 'mocassins': ['mocassins-2'], 'jupe-crayon': ['jupe-crayon-2', 'jupe-crayon-3'],
    'pagne-wax': ['pagne-wax-2'], 'ciment': ['ciment-2'], 'marteau': ['marteau-2'], 'galaxy-a15': ['galaxy-a15-2', 'galaxy-a15-3'],
    'iphone12': ['iphone12-2'], 'enceinte': ['enceinte-2'], 'tecno': ['tecno-2'], 'laptop': ['laptop-2'], 'lave-linge': ['lave-linge-2'],
}


def attach():
    """Pose les photos réelles sur les articles de démonstration : la principale, puis celles de la galerie (5 au plus).

    Un article qui a déjà des photos du vendeur (sans crédit) n'est pas touché. Renvoie le nombre de photos ajoutées."""
    from .constants import MAX_PHOTOS
    cred = credits()
    cache = {}
    n = 0
    products = list(Product.objects.filter(pk__in=list(BY_ID)).prefetch_related('photos'))
    products += list(Product.objects.filter(name__in=list(BY_NAME)).prefetch_related('photos'))
    for p in products:
        key = BY_ID.get(p.id) or BY_NAME.get(p.name)
        if not key:
            continue
        have = list(p.photos.all())
        if any(not ph.credit for ph in have):
            continue  # photos du vendeur
        keys = [k for k in [key] + EXTRA.get(key, []) if (DIR / f'{k}.jpg').exists()][:MAX_PHOTOS]
        for pos, k in enumerate(keys[len(have):], start=len(have)):
            if k not in cache:
                path = DIR / f'{k}.jpg'
                main, small = images.process(SimpleUploadedFile(path.name, path.read_bytes(), content_type='image/jpeg'))
                cache[k] = (main.read(), small.read())
            main, small = cache[k]
            c = cred.get(k, {})
            Photo.objects.create(product=p, image=ContentFile(main, name=f'{k}.jpg'), thumb=ContentFile(small, name=f'{k}.jpg'), position=pos,
                                 credit=credit_text(c) if c else '', credit_url=c.get('source', '')[:400])
            n += 1
    return n
