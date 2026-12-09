"""Restaure une sauvegarde faite par bnb_backup dans une base neuve (après « migrate »)."""
import os
import tempfile
import zipfile
from pathlib import Path

from django.conf import settings
from django.core.management import BaseCommand, CommandError, call_command

from bnb.models import Shop


class Command(BaseCommand):
    help = 'Restaure base, photos et documents chiffrés depuis un fichier bnb-….zip. La base doit être vide (sinon --force).'

    def add_arguments(self, parser):
        parser.add_argument('fichier')
        parser.add_argument('--force', action='store_true', help='restaurer même si la base contient déjà des boutiques')

    def handle(self, **o):
        src = Path(o['fichier'])
        if not src.exists():
            raise CommandError(f'Fichier introuvable : {src}')
        if Shop.objects.exists() and not o['force']:
            raise CommandError('La base contient déjà des boutiques. Restaurez dans une base neuve, ou ajoutez --force.')
        clear = None
        if src.suffix == '.bnbk':  # sauvegarde chiffrée : déchiffrée avec BNB_BACKUP_KEY dans un fichier temporaire
            from bnb import backup
            fd, clear = tempfile.mkstemp(suffix='.zip')
            os.close(fd)
            try:
                backup.decrypt_file(src, clear)
            except backup.BackupError as e:
                os.remove(clear)
                raise CommandError(str(e))
        try:
            self._restore(zipfile.ZipFile(clear or src), src)
        finally:
            if clear:
                os.remove(clear)

    def _restore(self, zf, src):
        with zf as z:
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
            n = self._extract(z, 'media/', Path(settings.MEDIA_ROOT))
            d = self._extract(z, 'prive/', Path(settings.PRIVATE_ROOT))
        self.stdout.write(self.style.SUCCESS(f'Sauvegarde restaurée : {src.name} ({n} photo(s), {d} document(s) chiffré(s)).'))
        if d:
            self.stdout.write('Les documents se lisent avec la même clé qu’au moment de la sauvegarde (BNB_DOCS_KEY).')

    @staticmethod
    def _extract(z, prefix, folder):
        root = folder.resolve()
        n = 0
        for name in z.namelist():
            if name.startswith(prefix) and not name.endswith('/'):
                dest = (root / name[len(prefix):]).resolve()
                if root not in dest.parents:  # chemin piégé (« ../ ») : ignoré
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(z.read(name))
                n += 1
        return n
