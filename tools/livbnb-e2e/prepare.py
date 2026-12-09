"""Essai LivBNB sur émulateur : prépare un livreur en ligne avec une mission proposée (exécuté par manage.py shell)."""
import json
from datetime import timedelta

from django.contrib.auth.hashers import make_password
from django.utils.timezone import now

from bnb.models import Agent, Order

a = Agent.objects.exclude(status='suspendu').order_by('name').first()
Agent.objects.filter(pk=a.pk).update(status='actif', online=True, code=make_password('246813'), vehicle='moto', lat=None, lng=None, gps_at=None,
                                     acc=None)
Order.objects.filter(agent=a, liv__in=['proposee', 'acceptee', 'enroute', 'recue']).update(liv='aucun', agent=None)
o = (Order.objects.filter(liv='proposee').exclude(status='annulee').first()
     or Order.objects.filter(liv='aucun').exclude(status='annulee').first())
# offre valable 20 minutes : le temps de l'essai
Order.objects.filter(pk=o.pk).update(agent=a, liv='proposee', offered_at=now() + timedelta(minutes=20))
print(json.dumps({'id': a.id, 'name': a.name, 'phone': a.phone, 'code': '246813', 'order': o.num}))
