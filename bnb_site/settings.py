"""Réglages Django de Boutique nde Biso.

Tout se règle par des variables d'environnement (ou un fichier .env à la racine) :
  BNB_ENV=production               serveur en ligne : BNB refuse de démarrer s'il manque un réglage indispensable
  BNB_DEBUG=1                      mode développement sur un PC (désactivé par défaut)
  BNB_SECRET_KEY=…                 clé secrète (générée dans .secret_key si absente)
  BNB_ALLOWED_HOSTS=bnb.example.cd,www.bnb.example.cd
  BNB_HTTPS=1                      site servi en HTTPS : cookies sécurisés, HSTS, redirection
  BNB_DB=sqlite | mysql | postgresql
  BNB_DB_NAME, BNB_DB_USER, BNB_DB_PASSWORD, BNB_DB_HOST, BNB_DB_PORT
  BNB_PAWAPAY_TOKEN, BNB_PAWAPAY_ENV  paiements Mobile Money réels (voir bnb/pawapay.py)
  BNB_SMS_PROVIDER, BNB_SMS_FALLBACK  SMS réels (voir bnb/notify.py)
  BNB_MAPTILER_KEY, BNB_ORS_KEY    fond de carte MapTiler, itinéraires OpenRouteService
  BNB_BACKUP_KEY, BNB_S3_*         sauvegardes chiffrées et photos hors du serveur (voir DEPLOIEMENT.md)
  BNB_DOCS_KEY=…                   clé de chiffrement des documents des établissements (bnb_cle_documents)
  BNB_PRIVATE_ROOT=…               dossier privé des documents chiffrés (prive/ par défaut, jamais servi par le site)
"""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv():
    f = BASE_DIR / '.env'
    if not f.exists():
        return
    for line in f.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        k, v = line.split('=', 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


def env(key, default=''):
    return os.environ.get(key, default)


def _secret_key():
    if env('BNB_SECRET_KEY'):
        return env('BNB_SECRET_KEY')
    f = BASE_DIR / '.secret_key'
    if not f.exists():
        f.write_text(secrets.token_urlsafe(50), encoding='utf-8')
    return f.read_text(encoding='utf-8').strip()


SECRET_KEY = _secret_key()
DEBUG = env('BNB_DEBUG', '0') == '1'
PRODUCTION = env('BNB_ENV', '') == 'production'
HTTPS = env('BNB_HTTPS', '0') == '1'
ALLOWED_HOSTS = [h.strip() for h in env('BNB_ALLOWED_HOSTS', '*' if DEBUG else 'localhost,127.0.0.1').split(',') if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in env('BNB_CSRF_ORIGINS', '').split(',') if o.strip()]
# Mise en ligne avec docker-compose : BNB_DOMAIN suffit (hôte autorisé, origine de confiance, liens des SMS)
if env('BNB_DOMAIN'):
    _dom = env('BNB_DOMAIN').strip().lower()
    ALLOWED_HOSTS += [h for h in (_dom, 'www.' + _dom) if h not in ALLOWED_HOSTS]
    CSRF_TRUSTED_ORIGINS += [o for o in (f'https://{_dom}', f'https://www.{_dom}') if o not in CSRF_TRUSTED_ORIGINS]

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'bnb',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'bnb.middleware.StaffFrenchMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'bnb.middleware.SecurityHeadersMiddleware',
    'bnb.middleware.AdminGateMiddleware',
    'bnb.middleware.IdleTimeoutMiddleware',
    'bnb.middleware.DeviceMiddleware',
]
try:  # fichiers statiques servis par Django lui-même en production (whitenoise)
    import whitenoise  # noqa: F401
    MIDDLEWARE.insert(1, 'whitenoise.middleware.WhiteNoiseMiddleware')
except ImportError:
    pass

ROOT_URLCONF = 'bnb_site.urls'
WSGI_APPLICATION = 'bnb_site.wsgi.application'

TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates',
    'DIRS': [],
    'APP_DIRS': True,
    'OPTIONS': {'context_processors': [
        'django.template.context_processors.request',
        'django.template.context_processors.i18n',
        'django.contrib.auth.context_processors.auth',
        'django.contrib.messages.context_processors.messages',
        'bnb.context.bnb',
    ]},
}]

_db = env('BNB_DB', 'sqlite')
if _db == 'mysql':
    try:
        import pymysql
        pymysql.install_as_MySQLdb()
    except ImportError:
        pass
    DATABASES = {'default': {
        'ENGINE': 'django.db.backends.mysql', 'NAME': env('BNB_DB_NAME', 'bnb'), 'USER': env('BNB_DB_USER', 'root'),
        'PASSWORD': env('BNB_DB_PASSWORD'), 'HOST': env('BNB_DB_HOST', '127.0.0.1'), 'PORT': env('BNB_DB_PORT', '3306'),
        'OPTIONS': {'charset': 'utf8mb4'},
    }}
elif _db == 'postgresql':
    DATABASES = {'default': {
        'ENGINE': 'django.db.backends.postgresql', 'NAME': env('BNB_DB_NAME', 'bnb'), 'USER': env('BNB_DB_USER', 'bnb'),
        'PASSWORD': env('BNB_DB_PASSWORD'), 'HOST': env('BNB_DB_HOST', '127.0.0.1'), 'PORT': env('BNB_DB_PORT', '5432'),
    }}
else:
    DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': BASE_DIR / env('BNB_DB_NAME', 'bnb.sqlite3')}}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
AUTH_USER_MODEL = 'bnb.User'
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]
LOGIN_URL = 'bnb:login'

LANGUAGE_CODE = 'fr'
# Market, LivBNB et SMS aux clients : français, lingala, swahili, anglais (tools/i18n). Espace boutique et Console : français.
LANGUAGES = [('fr', 'Français'), ('ln', 'Lingála'), ('sw', 'Kiswahili'), ('en', 'English')]
LOCALE_PATHS = [BASE_DIR / 'bnb' / 'locale']
LANGUAGE_COOKIE_NAME = 'bnb_langue'
LANGUAGE_COOKIE_AGE = 365 * 24 * 3600
import django.conf.locale  # noqa: E402  (le lingala n'est pas livré avec Django)
django.conf.locale.LANG_INFO.setdefault('ln', {'bidi': False, 'code': 'ln', 'name': 'Lingala', 'name_local': 'Lingála'})
TIME_ZONE = 'Africa/Kinshasa'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
SERVE_MEDIA = env('BNB_SERVE_MEDIA', '1') == '1'
# Documents des établissements : chiffrés (AES-256-GCM) dans un dossier privé, hors de MEDIA_ROOT
PRIVATE_ROOT = Path(env('BNB_PRIVATE_ROOT') or BASE_DIR / 'prive')
if len(__import__('sys').argv) > 1 and __import__('sys').argv[1] == 'test':  # les tests n'écrivent pas dans le vrai dossier privé
    PRIVATE_ROOT = Path(__import__('tempfile').gettempdir()) / 'bnb-tests-prive'
    MEDIA_ROOT = Path(__import__('tempfile').gettempdir()) / 'bnb-tests-media'
DOCS_KEYS = env('BNB_DOCS_KEY')
# Factures normalisées : connecteur du DEF ou du SFE homologué par la DGI (facultatif, voir bnb/fiscal.py)
DEF_API_URL = env('BNB_DEF_API_URL')
DEF_API_TOKEN = env('BNB_DEF_API_TOKEN')
DATA_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 8 * 1024 * 1024

# Cache commun à tous les processus (gunicorn lance plusieurs processus) : codes SMS, limites d'essais, réglages.
# Table créée par « python manage.py createcachetable » (fait au démarrage du conteneur).
CACHES = {'default': {'BACKEND': 'django.core.cache.backends.db.DatabaseCache', 'LOCATION': 'bnb_cache',
                      'OPTIONS': {'MAX_ENTRIES': 50000, 'CULL_FREQUENCY': 4}}}
# Adresse IP réelle des visiteurs derrière le proxy HTTPS (Caddy) : nombre de proxys de confiance devant Django
TRUSTED_PROXIES = int(env('BNB_TRUSTED_PROXIES', '1' if env('BNB_DOMAIN') else '0') or 0)

# ---------- sécurité ----------
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_AGE = 14 * 24 * 3600
# Déconnexion après inactivité (minutes) : Console BNB, Espace boutique
CONSOLE_IDLE_MINUTES = int(env('BNB_CONSOLE_IDLE', '30'))
SHOP_IDLE_MINUTES = int(env('BNB_SHOP_IDLE', '240'))
# Administration technique Django : fermée sauf BNB_DJANGO_ADMIN=1 (et réservée au super-admin)
DJANGO_ADMIN = env('BNB_DJANGO_ADMIN', '0') == '1'
CSRF_COOKIE_SAMESITE = 'Lax'
X_FRAME_OPTIONS = 'DENY'
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
DATA_UPLOAD_MAX_NUMBER_FIELDS = 2000
FILE_UPLOAD_MAX_MEMORY_SIZE = 4 * 1024 * 1024
# Fichiers statiques : noms avec empreinte, compressés et gardés en cache un an par les navigateurs (après collectstatic)
if env('BNB_STATIC_MANIFEST', '0') == '1':
    STORAGES = {'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
                'staticfiles': {'BACKEND': 'bnb.storage.Statiques'}}
    WHITENOISE_MANIFEST_STRICT = False
if HTTPS:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = env('BNB_SSL_REDIRECT', '1') == '1'
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False

# ---------- cartes : MapTiler (fond de carte) et OpenRouteService (itinéraires par la route) ----------
# La clé MapTiler est visible dans les pages (tuiles) : limitez-la à votre domaine dans le tableau de bord MapTiler.
# La clé OpenRouteService reste sur le serveur : les itinéraires passent par /api/itineraire/.
MAPTILER_KEY = env('BNB_MAPTILER_KEY')
MAPTILER_STYLE = env('BNB_MAPTILER_STYLE', 'streets-v2')
MAP_TILES = (f'https://api.maptiler.com/maps/{MAPTILER_STYLE}/256/{{z}}/{{x}}/{{y}}.png?key={MAPTILER_KEY}' if MAPTILER_KEY else '')
MAP_ATTR = '© MapTiler © contributeurs OpenStreetMap'
ORS_KEY = env('BNB_ORS_KEY')
MAP_ROUTER = '/api/itineraire/' if ORS_KEY else ''

# ---------- paiements Mobile Money réels : pawaPay (voir bnb/pawapay.py) ----------
PAWAPAY_TOKEN = env('BNB_PAWAPAY_TOKEN')
PAWAPAY_ENV = env('BNB_PAWAPAY_ENV', 'sandbox')
PAWAPAY_TIMEOUT = int(env('BNB_PAWAPAY_TIMEOUT', '25'))

# ---------- alertes SMS et WhatsApp (voir bnb/notify.py) ; adresse publique du site pour les liens envoyés ----------
PUBLIC_URL = env('BNB_PUBLIC_URL', f'https://{env("BNB_DOMAIN").strip()}' if env('BNB_DOMAIN') else '')
SMS_PROVIDER = env('BNB_SMS_PROVIDER', '')
SMS_FALLBACK = env('BNB_SMS_FALLBACK', '')
WHATSAPP_PROVIDER = env('BNB_WHATSAPP_PROVIDER', '')
NOTIFY_FIRST = env('BNB_NOTIFY_FIRST', 'whatsapp')
AT_USERNAME, AT_API_KEY, AT_SENDER = env('BNB_AT_USERNAME', ''), env('BNB_AT_API_KEY', ''), env('BNB_AT_SENDER', '')
TWILIO_SID, TWILIO_TOKEN = env('BNB_TWILIO_SID', ''), env('BNB_TWILIO_TOKEN', '')
TWILIO_FROM, TWILIO_WA_FROM = env('BNB_TWILIO_FROM', ''), env('BNB_TWILIO_WA_FROM', '')
WA_TOKEN, WA_PHONE_ID, WA_TEMPLATE = env('BNB_WA_TOKEN', ''), env('BNB_WA_PHONE_ID', ''), env('BNB_WA_TEMPLATE', '')
ALERT_PHONES = [p.strip() for p in env('BNB_ALERT_PHONES', '').split(',') if p.strip()]  # alertes techniques (équipe BNB)

# ---------- sauvegardes chiffrées et stockage hors du serveur (voir bnb/backup.py et DEPLOIEMENT.md) ----------
BACKUP_KEY = env('BNB_BACKUP_KEY')
S3_BUCKET, S3_BACKUP_BUCKET = env('BNB_S3_BUCKET'), env('BNB_S3_BACKUP_BUCKET')
S3_ENDPOINT, S3_REGION = env('BNB_S3_ENDPOINT'), env('BNB_S3_REGION', 'auto')
S3_ACCESS_KEY, S3_SECRET_KEY = env('BNB_S3_ACCESS_KEY'), env('BNB_S3_SECRET_KEY')
S3_PUBLIC_URL = env('BNB_S3_PUBLIC_URL')  # adresse publique des photos (domaine du compartiment), ex. https://photos.bnb.cd
if S3_BUCKET:  # photos des articles sur un stockage objet compatible S3 (Cloudflare R2, Backblaze B2, Wasabi, AWS…)
    STORAGES = dict(globals().get('STORAGES') or {'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}})
    STORAGES['default'] = {'BACKEND': 'bnb.s3.S3Storage'}

# ---------- notifications sur le téléphone (Web Push, clés VAPID : python manage.py bnb_cles_push) ----------
VAPID_PUBLIC = env('BNB_VAPID_PUBLIC')
VAPID_PRIVATE = env('BNB_VAPID_PRIVATE')
VAPID_SUBJECT = env('BNB_VAPID_SUBJECT', 'mailto:support@bnb.cd')

# ---------- supervision ----------
SENTRY_DSN = env('BNB_SENTRY_DSN')
if SENTRY_DSN:
    try:
        import sentry_sdk
        sentry_sdk.init(dsn=SENTRY_DSN, traces_sample_rate=float(env('BNB_SENTRY_TRACES', '0') or 0), send_default_pii=False,
                        environment='production' if PRODUCTION else 'test')
    except ImportError:
        pass

LOGGING = {
    'version': 1, 'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}, 'journal': {'class': 'bnb.supervision.DbErrorHandler', 'level': 'ERROR'}},
    'loggers': {'bnb': {'handlers': ['console', 'journal'], 'level': 'INFO'},
                'django.request': {'handlers': ['console', 'journal'], 'level': 'ERROR', 'propagate': False}},
}
