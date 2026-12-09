"""Clé de chiffrement des documents des établissements (BNB_DOCS_KEY)."""
from django.core.management import BaseCommand

from bnb import documents, vault


class Command(BaseCommand):
    help = ('Affiche une nouvelle clé pour BNB_DOCS_KEY. Avec --rechiffrer : rechiffre avec la première clé de BNB_DOCS_KEY '
            'les documents chiffrés avec une ancienne clé (BNB_DOCS_KEY=nouvelle,ancienne).')

    def add_arguments(self, parser):
        parser.add_argument('--rechiffrer', action='store_true', help='rechiffrer les documents avec la clé actuelle')
        parser.add_argument('--sauvegarde', action='store_true', help='afficher une clé pour BNB_BACKUP_KEY (sauvegardes chiffrées)')

    def handle(self, **o):
        if o['sauvegarde']:
            self.stdout.write('Clé des sauvegardes (à placer dans .env, et à garder en lieu sûr hors du serveur) :\n')
            self.stdout.write(f'BNB_BACKUP_KEY={vault.new_key()}\n')
            return
        if o['rechiffrer']:
            n = documents.rotate()
            self.stdout.write(self.style.SUCCESS(f'{n} document(s) rechiffré(s) avec la clé actuelle. Vous pouvez retirer l’ancienne clé de BNB_DOCS_KEY.'))
            return
        self.stdout.write('Nouvelle clé (à placer dans .env, et à garder en lieu sûr hors du serveur) :\n')
        self.stdout.write(f'BNB_DOCS_KEY={vault.new_key()}\n')
        if vault.using_derived_key():
            self.stdout.write(self.style.WARNING('Les documents déjà envoyés sont chiffrés avec une clé dérivée de BNB_SECRET_KEY : après avoir '
                                                 'ajouté BNB_DOCS_KEY, lancez « python manage.py bnb_cle_documents --rechiffrer ».'))
