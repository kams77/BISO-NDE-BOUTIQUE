"""Ajoute les photos réelles (licences libres) aux articles de démonstration d'une base déjà chargée, sans rien effacer."""
from django.core.management import BaseCommand

from bnb.demo_photos import DIR, attach


class Command(BaseCommand):
    help = 'Pose les photos réelles de bnb/fixtures/photos (principale et galerie) sur les articles de démonstration qui n’en ont pas encore.'

    def handle(self, **o):
        n = attach()
        total = len(list(DIR.glob('*.jpg')))
        if n:
            self.stdout.write(self.style.SUCCESS(f'{n} photo(s) ajoutée(s) aux articles de démonstration ({total} photos disponibles).'))
        else:
            self.stdout.write('Aucune photo ajoutée : les articles de démonstration ont déjà leurs photos, ou la base ne contient pas la démo.')
