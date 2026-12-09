"""Planificateur de BNB : SMS en file, vérification des paiements pawaPay, missions, remboursements automatiques,
versements aux livreurs, résumés, sauvegardes chiffrées, purge des données anciennes et alertes.

docker-compose lance « python manage.py bnb_worker » dans le service « worker ». Sur un PC : laissez cette commande
tourner dans une fenêtre, ou lancez « bnb_worker --une-fois » toutes les minutes (Planificateur de tâches)."""
import signal
import time

from django.core.management import BaseCommand, CommandError

from bnb import worker


class Command(BaseCommand):
    help = 'Lance le planificateur de BNB (toutes les tâches régulières).'

    def add_arguments(self, parser):
        parser.add_argument('--une-fois', action='store_true', help='lancer les tâches dues une seule fois, puis s’arrêter')
        parser.add_argument('--tache', default='', help='lancer tout de suite une seule tâche (ex. sauvegarde, sequestre)')
        parser.add_argument('--pause', type=int, default=5, help='secondes entre deux passages (5 par défaut)')

    def handle(self, **o):
        names = [j[0] for j in worker.JOBS]
        if o['tache']:
            if o['tache'] not in names:
                raise CommandError(f'Tâche inconnue. Tâches : {", ".join(names)}')
            for k, v in worker.tick(only=o['tache'], force=True).items():
                self.stdout.write(f'{k} : {v}')
            return
        if o['une_fois']:
            for k, v in worker.tick().items():
                self.stdout.write(f'{k} : {v}')
            return
        stop = {'now': False}

        def bye(*_a):
            stop['now'] = True
        signal.signal(signal.SIGTERM, bye)
        signal.signal(signal.SIGINT, bye)
        self.stdout.write(f'Planificateur BNB démarré ({len(names)} tâches : {", ".join(names)}).')
        while not stop['now']:
            worker.tick()
            for _ in range(max(1, o['pause'])):
                if stop['now']:
                    break
                time.sleep(1)
        self.stdout.write('Planificateur arrêté.')
