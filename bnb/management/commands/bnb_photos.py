"""Réenregistre les photos déjà en ligne : vérifiées, réduites à 1 600 px, sans métadonnées, avec leur vignette."""
from django.core.management import BaseCommand

from bnb import images
from bnb.models import Photo


class Command(BaseCommand):
    help = 'Crée les vignettes manquantes et allège les photos existantes (à lancer une fois après la mise à jour).'

    def add_arguments(self, parser):
        parser.add_argument('--toutes', action='store_true', help='traiter aussi les photos qui ont déjà une vignette')

    def handle(self, **o):
        done = bad = 0
        qs = Photo.objects.select_related('product') if o['toutes'] else Photo.objects.filter(thumb='').select_related('product')
        for ph in qs:
            try:
                with ph.image.open('rb') as f:
                    main, small = images.process(f)
            except (images.BadImage, FileNotFoundError, OSError):
                bad += 1
                continue
            old = ph.image.name
            ph.image.save('photo.jpg', main, save=False)
            ph.thumb.save('photo.jpg', small, save=False)
            ph.save(update_fields=['image', 'thumb'])
            if old != ph.image.name:
                ph.image.storage.delete(old)
            done += 1
        self.stdout.write(self.style.SUCCESS(f'{done} photo(s) allégée(s) avec vignette. {bad} illisible(s) ignorée(s).'))
