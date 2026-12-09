#!/bin/sh
# Au démarrage du conteneur : met la base à jour, puis lance la commande demandée (gunicorn par défaut).
set -e
if [ "$BNB_SKIP_MIGRATE" != "1" ]; then
  python manage.py migrate --noinput
  python manage.py createcachetable
fi
exec "$@"
