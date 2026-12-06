"""Importe l'export JSON de l'ancienne version de BNB (Console → Forfaits et réglages → Exporter toutes les données)."""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from ...loader import Loader
from ...models import Shop


class Command(BaseCommand):
    help = 'Importe un fichier bnb-export-AAAA-MM-JJ.json (ancienne version) dans la base Django.'

    def add_arguments(self, parser):
        parser.add_argument('fichier')
        parser.add_argument('--password', required=True, help='Mot de passe provisoire donné à chaque propriétaire et membre de l’équipe BNB')
        parser.add_argument('--force', action='store_true')

    def handle(self, *args, **o):
        if Shop.objects.exists() and not o['force']:
            raise CommandError('La base contient déjà des boutiques : importez dans une base vide, ou ajoutez --force.')
        if len(o['password']) < 8:
            raise CommandError('Le mot de passe provisoire doit contenir au moins 8 caractères.')
        data = json.loads(Path(o['fichier']).read_text(encoding='utf-8'))
        if data.get('format') != 'bnb-export':
            raise CommandError('Ce fichier n’est pas un export BNB.')
        ld = Loader(shift_ms=0, password=o['password'])
        n = ld.load(data.get('config'), data.get('collections') or {})
        self.stdout.write(self.style.SUCCESS('Import terminé : ' + ', '.join(f'{v} {k}' for k, v in n.items())))
        for name, login, role in ld.logins:
            self.stdout.write(f'  {login:<16} {role:<12} {name}')
