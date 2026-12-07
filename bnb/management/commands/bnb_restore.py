"""Restaure une sauvegarde faite par bnb_backup dans une base neuve (après « migrate »)."""
import os
import tempfile
import zipfile
from pathlib import Path

from django.conf import settings
from django.core.management import BaseCommand, CommandError, call_command

from bnb.models import Shop


class Command(BaseCommand):
    help = 'Restaure base et photos depuis un fichier bnb-….zip. La base doit être vide (sinon --force).'

    def add_arguments(self, parser):
        parser.add_argument('fichier')
        parser.add_argument('--force', action='store_true', help='restaurer même si la base contient déjà des boutiques')

    def handle(self, **o):
        src = Path(o['fichier'])
        if not src.exists():
            raise CommandError(f'Fichier introuvable : {src}')
        if Shop.objects.exists() and not o['force']:
            raise CommandError('La base contient déjà des boutiques. Restaurez dans une base neuve, ou ajoutez --force.')
        with zipfile.ZipFile(src) as z:
            if 'base.json' not in z.namelist():
                raise CommandError('Ce fichier n’est pas une sauvegarde BNB (base.json absent).')
            fd, tmp = tempfile.mkstemp(suffix='.json')
            os.close(fd)
            try:
                with open(tmp, 'wb') as out:
                    out.write(z.read('base.json'))
                call_command('loaddata', tmp, verbosity=0)
            finally:
                os.remove(tmp)
            media = Path(settings.MEDIA_ROOT).resolve()
            n = 0
            for name in z.namelist():
                if name.startswith('media/') and not name.endswith('/'):
                    dest = (media / name[6:]).resolve()
                    if media not in dest.parents:  # chemin piégé (« ../ ») : ignoré
                        continue
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(z.read(name))
                    n += 1
        self.stdout.write(self.style.SUCCESS(f'Sauvegarde restaurée : {src.name} ({n} photo(s)).'))
