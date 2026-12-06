"""Crée le premier super-admin de la Console BNB."""
import getpass

from django.core.management.base import BaseCommand, CommandError

from ...services import BnbError, create_staff_login


class Command(BaseCommand):
    help = 'Crée un super-admin de la Console BNB (identifiant : téléphone ou e-mail).'

    def add_arguments(self, parser):
        parser.add_argument('--nom', default='')
        parser.add_argument('--identifiant', default='')
        parser.add_argument('--mot-de-passe', dest='password', default='')

    def handle(self, *args, **o):
        name = o['nom'] or input('Nom du super-admin : ').strip()
        login = o['identifiant'] or input('Téléphone ou e-mail (identifiant) : ').strip()
        pw = o['password'] or getpass.getpass('Mot de passe (8 caractères au moins) : ')
        try:
            u = create_staff_login(name, 'super', login, pw)
        except BnbError as e:
            raise CommandError(str(e))
        u.is_staff = True
        u.is_superuser = True
        u.save()
        self.stdout.write(self.style.SUCCESS(f'Super-admin créé : {u.label} ({u.username}). Connexion : /console/'))
