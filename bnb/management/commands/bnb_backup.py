"""Sauvegarde complète : base de données (JSON, valable pour SQLite, MySQL et PostgreSQL), photos et documents chiffrés,
dans un seul fichier zip. La clé des documents (BNB_DOCS_KEY) n'y est jamais : gardez-la à part."""
import os
import tempfile
import zipfile
from pathlib import Path

from django.conf import settings
from django.core.management import BaseCommand, call_command
from django.utils import timezone


class Command(BaseCommand):
    help = 'Sauvegarde la base et les photos dans backups/bnb-AAAA-MM-JJ_HHMM.zip et garde les dernières sauvegardes.'

    def add_arguments(self, parser):
        parser.add_argument('--keep', type=int, default=14, help='nombre de sauvegardes gardées (14 par défaut)')
        parser.add_argument('--dir', default='', help='dossier des sauvegardes (BNB_BACKUP_DIR ou backups/ par défaut)')

    def handle(self, **o):
        folder = Path(o['dir'] or os.environ.get('BNB_BACKUP_DIR') or Path(settings.BASE_DIR) / 'backups')
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f'bnb-{timezone.localtime():%Y-%m-%d_%H%M}.zip'
        fd, tmp = tempfile.mkstemp(suffix='.json')
        os.close(fd)
        try:
            call_command('dumpdata', natural_foreign=True, natural_primary=True, output=tmp, verbosity=0,
                         exclude=['contenttypes', 'auth.permission', 'sessions', 'admin.logentry'])
            n_media = n_docs = 0
            with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as z:
                z.write(tmp, 'base.json')
                media = Path(settings.MEDIA_ROOT)
                if media.exists():
                    for f in media.rglob('*'):
                        if f.is_file():
                            z.write(f, 'media/' + f.relative_to(media).as_posix())
                            n_media += 1
                prive = Path(settings.PRIVATE_ROOT) / 'documents'
                if prive.exists():  # documents des établissements : copiés tels quels, donc toujours chiffrés
                    for f in prive.rglob('*.bnbx'):
                        z.write(f, 'prive/documents/' + f.relative_to(prive).as_posix())
                        n_docs += 1
        finally:
            os.remove(tmp)
        old = sorted(folder.glob('bnb-*.zip'))[:-max(1, o['keep'])]
        for f in old:
            f.unlink()
        size = target.stat().st_size / 1024 / 1024
        self.stdout.write(self.style.SUCCESS(f'Sauvegarde : {target} ({size:.1f} Mo, {n_media} photo(s), {n_docs} document(s) chiffré(s)). {len(old)} ancienne(s) supprimée(s).'))
