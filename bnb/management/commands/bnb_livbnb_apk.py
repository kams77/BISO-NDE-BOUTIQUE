"""Dépose l'application Android LivBNB (APK) sur le serveur : bouton de téléchargement et mise à jour proposée aux livreurs."""
from django.core.management import BaseCommand, CommandError

from bnb import apk


class Command(BaseCommand):
    help = 'Dépose livbnb.apk sur le serveur BNB (media/telechargements) : les livreurs le téléchargent ou reçoivent la mise à jour.'

    def add_arguments(self, parser):
        parser.add_argument('fichier', help='Chemin de l’APK, par exemple C:\\Users\\moi\\Downloads\\livbnb.apk')

    def handle(self, fichier, **o):
        try:
            info = apk.install(fichier)
        except FileNotFoundError:
            raise CommandError(f'Fichier introuvable : {fichier}')
        except apk.BadApk as e:
            raise CommandError(str(e))
        note = ' (version de test)' if info['package'] != apk.PACKAGE else ''
        self.stdout.write(self.style.SUCCESS(
            f'LivBNB {info["name"]} (n° {info["code"]}){note} déposé sur le serveur : {info["size"] // 1024} Ko. '
            'Les livreurs le téléchargent depuis l’écran LivBNB, et l’application installée leur propose la mise à jour.'))
