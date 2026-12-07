"""Résumés des ventes envoyés par SMS ou WhatsApp aux boutiques qui les ont demandés (Rapports > Résumé).

À lancer toutes les heures (docker-compose le fait ; sous Windows : Planificateur de tâches). Chaque boutique reçoit
au plus un résumé par jour, à partir de 7 h : celui de la veille (quotidien) ou de la semaine écoulée (le lundi)."""
from datetime import timedelta

from django.core.management import BaseCommand
from django.utils import timezone

from bnb import notify
from bnb import reports as R
from bnb.models import Shop


class Command(BaseCommand):
    help = 'Envoie les résumés de ventes quotidiens ou hebdomadaires par SMS ou WhatsApp.'

    def add_arguments(self, parser):
        parser.add_argument('--heure', type=int, default=7, help='heure locale à partir de laquelle envoyer (7 par défaut)')
        parser.add_argument('--maintenant', action='store_true', help='envoyer tout de suite, quelle que soit l’heure (essai)')

    def handle(self, **o):
        now = timezone.localtime()
        if now.hour < o['heure'] and not o['maintenant']:
            self.stdout.write('Trop tôt : les résumés partent à partir de %d h.' % o['heure'])
            return
        today = now.date()
        n = 0
        for shop in Shop.objects.exclude(report_freq='').filter(status='active').exclude(type='depot'):
            if shop.report_sent == today:
                continue
            y = today - timedelta(days=1)
            if shop.report_freq == 'jour':
                p = R.Period('perso', y, y)
            elif shop.report_freq == 'semaine' and today.weekday() == 0:
                p = R.Period('perso', today - timedelta(days=7), y)
            else:
                continue
            notify.event('resume', shop=shop, msg=R.summary_text(shop, p))
            shop.report_sent = today
            shop.save(update_fields=['report_sent'])
            n += 1
        self.stdout.write(self.style.SUCCESS(f'{n} résumé(s) envoyé(s).'))
