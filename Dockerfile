# Image de production de Boutique nde Biso : Django + gunicorn, fichiers statiques servis par whitenoise.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 BNB_STATIC_MANIFEST=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt "gunicorn>=22.0" "psycopg[binary]>=3.1"

COPY . .
RUN useradd --create-home --uid 1000 bnb \
    && mkdir -p /app/media /app/prive /app/backups /app/staticfiles \
    && BNB_SECRET_KEY=construction-seulement python manage.py collectstatic --noinput -v0 \
    && chown -R bnb:bnb /app
USER bnb

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s CMD python -c "import os, urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:8000/api/ping/', headers={'Host': os.environ.get('BNB_DOMAIN') or 'localhost', 'X-Forwarded-Proto': 'https'}), timeout=4)"
ENTRYPOINT ["sh", "deploy/entrypoint.sh"]
CMD ["gunicorn", "bnb_site.wsgi", "--bind", "0.0.0.0:8000", "--workers", "3", "--threads", "2", "--timeout", "60", "--access-logfile", "-"]
