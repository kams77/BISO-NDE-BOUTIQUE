"""Charge les données de démonstration (boutiques, articles, commandes, livreurs fictifs)."""
import json
import time
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from django.db import transaction

from ...demo_docs import load as load_docs
from ...demo_photos import attach as attach_photos
from ...demo_electro import extras as demo_extras
from ...demo_gestion import load as load_gestion
from ...demo_electro import load as load_electro
from ...loader import Loader
from ...models import Shop


class Command(BaseCommand):
    help = 'Charge les données de démonstration de BNB. Les dates sont rapprochées d’aujourd’hui.'

    def add_arguments(self, parser):
        parser.add_argument('--password', default='Kin2026!demo', help='Mot de passe provisoire de tous les accès de démonstration')
        parser.add_argument('--force', action='store_true', help='Charger même si la base contient déjà des boutiques')
        parser.add_argument('--sans-photos', action='store_true', help='Garder les dessins au lieu des photos réelles des articles')

    def handle(self, *args, **o):
        if Shop.objects.exists() and not o['force']:
            raise CommandError('La base contient déjà des boutiques : ajoutez --force pour charger quand même (sur une base vide de préférence).')
        data = json.loads((Path(__file__).resolve().parents[2] / 'fixtures' / 'demo.json').read_text(encoding='utf-8'))
        shift = int(time.time() * 1000) - int(data.get('seedNow') or time.time() * 1000)
        cols = {k: v for k, v in data.items() if isinstance(v, list)}
        ld = Loader(shift_ms=shift, password=o['password'])
        n = ld.load(data.get('config'), cols)
        with transaction.atomic():  # rayon Électro : électroménager, téléphones, garanties et SAV
            for k, v in load_electro(o['password'], ld.logins).items():
                n[k] = n.get(k, 0) + v
            for k, v in demo_extras().items():
                n[k] = n.get(k, 0) + v
        for k, v in load_docs().items():  # spécimens chiffrés pour la boutique en attente de validation
            n[k] = n.get(k, 0) + v
        if not o['sans_photos']:  # photos réelles des articles (licences libres)
            n['photos'] = attach_photos()
        for k, v in load_gestion().items():  # promotions, caisse, retours, factures
            n[k] = n.get(k, 0) + v
        self.stdout.write(self.style.SUCCESS('Données de démonstration chargées : ' + ', '.join(f'{v} {k}' for k, v in n.items())))
        self.stdout.write(f'Mot de passe de tous les accès : {o["password"]}')
        for name, login, role in ld.logins:
            self.stdout.write(f'  {login:<16} {role:<12} {name}')
