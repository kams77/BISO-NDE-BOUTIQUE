"""Séquestre des clés : copie chiffrée par une phrase secrète des clés sans lesquelles les données sont perdues.

Les documents des boutiques (BNB_DOCS_KEY), les sauvegardes (BNB_BACKUP_KEY), les sessions (BNB_SECRET_KEY) et les
notifications (BNB_VAPID_*) deviennent illisibles si la clé disparaît avec le serveur. Cette commande en écrit une copie
chiffrée (scrypt + AES-256-GCM) à garder hors ligne (clé USB au coffre, chez deux personnes de confiance), puis sait
la relire. La phrase secrète n'est jamais enregistrée : sans elle, la copie est inutilisable."""
import getpass
import json
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from django.core.management import BaseCommand, CommandError
from django.utils import timezone

KEYS = ['BNB_SECRET_KEY', 'BNB_DOCS_KEY', 'BNB_BACKUP_KEY', 'BNB_VAPID_PUBLIC', 'BNB_VAPID_PRIVATE', 'BNB_PAWAPAY_TOKEN',
        'BNB_DB_PASSWORD']
MAGIC = b'BNBSEQ1'


def _kdf(phrase, salt):
    return Scrypt(salt=salt, length=32, n=2 ** 17, r=8, p=1).derive(phrase.encode())


def seal(values, phrase):
    salt, nonce = os.urandom(16), os.urandom(12)
    body = json.dumps({'cree': timezone.now().isoformat(), 'cles': values}).encode()
    return MAGIC + salt + nonce + AESGCM(_kdf(phrase, salt)).encrypt(nonce, body, MAGIC)


def unseal(blob, phrase):
    if not blob.startswith(MAGIC):
        raise CommandError('Ce fichier n’est pas un séquestre de clés BNB.')
    salt, nonce, ct = blob[7:23], blob[23:35], blob[35:]
    try:
        return json.loads(AESGCM(_kdf(phrase, salt)).decrypt(nonce, ct, MAGIC))
    except InvalidTag as e:
        raise CommandError('Phrase secrète incorrecte ou fichier altéré.') from e


class Command(BaseCommand):
    help = 'Écrit une copie chiffrée des clés de BNB (séquestre), ou la relit avec --lire.'

    def add_arguments(self, parser):
        parser.add_argument('fichier', help='fichier de séquestre à écrire (ou à lire avec --lire)')
        parser.add_argument('--lire', action='store_true', help='déchiffrer et afficher les clés du fichier')

    def _phrase(self, confirm):
        p = os.environ.get('BNB_SEQUESTRE_PHRASE') or getpass.getpass('Phrase secrète (12 caractères au moins) : ')
        if len(p) < 12:
            raise CommandError('Phrase secrète trop courte (12 caractères au moins).')
        if confirm and not os.environ.get('BNB_SEQUESTRE_PHRASE') and getpass.getpass('Répétez la phrase secrète : ') != p:
            raise CommandError('Les deux phrases ne correspondent pas.')
        return p

    def handle(self, **o):
        path = o['fichier']
        if o['lire']:
            with open(path, 'rb') as f:
                d = unseal(f.read(), self._phrase(False))
            self.stdout.write(f'Séquestre du {d["cree"]} :')
            for k, v in d['cles'].items():
                self.stdout.write(f'{k}={v}')
            return
        values = {k: os.environ[k] for k in KEYS if os.environ.get(k)}
        if 'BNB_DOCS_KEY' not in values:
            self.stdout.write(self.style.WARNING('BNB_DOCS_KEY absente : les documents sont chiffrés avec une clé dérivée de BNB_SECRET_KEY.'))
        blob = seal(values, self._phrase(True))
        with open(path, 'wb') as f:
            f.write(blob)
        os.chmod(path, 0o600)
        self.stdout.write(self.style.SUCCESS(f'Séquestre écrit : {path} ({len(values)} clé(s) : {", ".join(values)}). '
                                             'Gardez-le hors ligne, en deux exemplaires, avec la phrase secrète conservée séparément.'))
