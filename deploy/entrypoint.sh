#!/bin/sh
# Au démarrage du conteneur : met la base à jour, puis lance la commande demandée (gunicorn par défaut).
set -e
python manage.py migrate --noinput
python manage.py createcachetable
exec "$@"
