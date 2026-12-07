"""Réglages Django de Boutique nde Biso.

Tout se règle par des variables d'environnement (ou un fichier .env à la racine) :
  BNB_DEBUG=1                      mode développement (0 en production)
  BNB_SECRET_KEY=…                 clé secrète (générée dans .secret_key si absente)
  BNB_ALLOWED_HOSTS=bnb.example.cd,www.bnb.example.cd
  BNB_HTTPS=1                      site servi en HTTPS : cookies sécurisés, HSTS, redirection
  BNB_DB=sqlite | mysql | postgresql
  BNB_DB_NAME, BNB_DB_USER, BNB_DB_PASSWORD, BNB_DB_HOST, BNB_DB_PORT
  BNB_VIPPI_SECRET=…               secret partagé avec Vippi (signature des notifications)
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
DEBUG = env('BNB_DEBUG', '1') == '1'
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
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'bnb.middleware.SecurityHeadersMiddleware',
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

CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}

# ---------- sécurité ----------
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_AGE = 14 * 24 * 3600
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

# ---------- Vippi (agrégateur de paiement) ----------
# Cartes : fond OpenStreetMap et itinéraires par la route (OSRM). Pour un trafic important, prenez un fournisseur
# de tuiles avec clé (MapTiler, Stadia, Mapbox…) et votre propre serveur OSRM ; BNB_MAP_ROUTER vide = lignes droites.
MAP_TILES = env('BNB_MAP_TILES', 'https://tile.openstreetmap.org/{z}/{x}/{y}.png')
MAP_ATTR = env('BNB_MAP_ATTR', '© contributeurs OpenStreetMap')
MAP_ROUTER = env('BNB_MAP_ROUTER', 'https://router.project-osrm.org/route/v1/driving/')

# Alertes SMS et WhatsApp (voir bnb/notify.py) ; adresse publique du site pour les liens envoyés
PUBLIC_URL = env('BNB_PUBLIC_URL', f'https://{env("BNB_DOMAIN").strip()}' if env('BNB_DOMAIN') else '')
SMS_PROVIDER = env('BNB_SMS_PROVIDER', 'simulation')
WHATSAPP_PROVIDER = env('BNB_WHATSAPP_PROVIDER', '')
NOTIFY_FIRST = env('BNB_NOTIFY_FIRST', 'whatsapp')
AT_USERNAME, AT_API_KEY, AT_SENDER = env('BNB_AT_USERNAME', ''), env('BNB_AT_API_KEY', ''), env('BNB_AT_SENDER', '')
TWILIO_SID, TWILIO_TOKEN = env('BNB_TWILIO_SID', ''), env('BNB_TWILIO_TOKEN', '')
TWILIO_FROM, TWILIO_WA_FROM = env('BNB_TWILIO_FROM', ''), env('BNB_TWILIO_WA_FROM', '')
WA_TOKEN, WA_PHONE_ID, WA_TEMPLATE = env('BNB_WA_TOKEN', ''), env('BNB_WA_PHONE_ID', ''), env('BNB_WA_TEMPLATE', '')

VIPPI_MODE = env('BNB_VIPPI_MODE', 'simulation')
VIPPI_SECRET = env('BNB_VIPPI_SECRET', 'simulation-locale')

LOGGING = {
    'version': 1, 'disable_existing_loggers': False,
    'handlers': {'console': {'class': 'logging.StreamHandler'}},
    'loggers': {'bnb': {'handlers': ['console'], 'level': 'INFO'}},
}
