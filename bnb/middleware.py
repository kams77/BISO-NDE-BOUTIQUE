"""En-têtes de sécurité ajoutés à chaque page : politique de contenu (CSP) et permissions du navigateur."""
from urllib.parse import urlparse

from django.conf import settings


def _origin(url):
    u = urlparse((url or '').replace('{s}', 'a').replace('{z}', '0').replace('{x}', '0').replace('{y}', '0'))
    return f'{u.scheme}://{u.netloc}' if u.scheme in ('http', 'https') and u.netloc else ''


def build_csp():
    tiles = _origin(settings.MAP_TILES)
    photos = _origin(getattr(settings, 'S3_PUBLIC_URL', '')) or (_origin(getattr(settings, 'S3_ENDPOINT', '')) if getattr(settings, 'S3_BUCKET', '') else '')
    parts = {
        'default-src': "'self'",
        'script-src': "'self'",
        # styles en ligne : couleurs des boutiques, hauteurs des graphiques, cartes Leaflet. Polices hébergées par BNB.
        'style-src': "'self' 'unsafe-inline'",
        'font-src': "'self' data:",
        'img-src': ' '.join(x for x in ("'self' data: blob:", tiles, photos) if x),
        'connect-src': "'self'",  # itinéraires : /api/itineraire/ sur le même site (la clé reste sur le serveur)
        'frame-ancestors': "'none'",
        'base-uri': "'self'",
        'form-action': "'self'",
        'object-src': "'none'",
        'manifest-src': "'self'",
        'worker-src': "'self'",
    }
    return '; '.join(f'{k} {v}' for k, v in parts.items())


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.csp = build_csp()

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith('/django-admin/'):
            return response  # l'administration technique garde ses propres règles
        ctype = response.headers.get('Content-Type', '')
        if ctype.startswith('text/html') or ctype.startswith('image/svg'):  # un PDF ou une image garde ses propres règles
            response.headers.setdefault('Content-Security-Policy', self.csp)
        # la position GPS est demandée par les pages BNB elles-mêmes (livreur, boutique, adresse de livraison)
        response.headers.setdefault('Permissions-Policy', 'geolocation=(self), camera=(), microphone=(), payment=(), usb=()')
        response.headers.setdefault('Cross-Origin-Opener-Policy', 'same-origin')
        return response


class StaffFrenchMiddleware:
    """Espace boutique, Console, connexion des équipes et administration : toujours en français (langue de travail).
    Le Market, LivBNB et les SMS aux clients suivent la langue choisie (français, lingala, swahili, anglais)."""
    PREFIXES = ('/boutique/', '/console/', '/securite/', '/connexion/', '/deconnexion/', '/mot-de-passe/', '/django-admin/', '/creer/',
                '/demo/', '/inscription/', '/docs/')

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith(self.PREFIXES):
            from django.utils import translation
            translation.activate('fr')
            request.LANGUAGE_CODE = 'fr'
        return self.get_response(request)


class AdminGateMiddleware:
    """Administration technique Django : fermée par défaut (BNB_DJANGO_ADMIN=1 pour l'ouvrir), puis réservée au
    super-admin de l'équipe BNB connecté avec la double vérification. Les autres reçoivent une page introuvable."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith('/django-admin/'):
            from django.http import Http404
            u = getattr(request, 'user', None)
            ok = (getattr(settings, 'DJANGO_ADMIN', False) and u is not None and u.is_authenticated and u.kind == 'admin'
                  and u.role == 'super' and u.is_superuser and u.totp_on)
            if not ok:
                raise Http404
        return self.get_response(request)


class IdleTimeoutMiddleware:
    """Déconnexion après inactivité : 30 minutes pour la Console BNB, 4 heures pour l'Espace boutique (réglables)."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        u = getattr(request, 'user', None)
        if u is not None and u.is_authenticated and not request.path.startswith('/static/'):
            import time
            from django.contrib import messages
            from django.contrib.auth import logout
            limit = (settings.CONSOLE_IDLE_MINUTES if u.kind == 'admin' else settings.SHOP_IDLE_MINUTES) * 60
            now, last = int(time.time()), request.session.get('seen')
            if last and limit and now - int(last) > limit:
                logout(request)
                messages.info(request, 'Vous avez été déconnecté après une période d’inactivité. Reconnectez-vous.')
            elif not last or now - int(last) > 60:  # écrit au plus une fois par minute
                request.session['seen'] = now
        return self.get_response(request)


class DeviceMiddleware:
    """Note la dernière activité de l'appareil connecté (liste « Appareils connectés » de Sécurité du compte)."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated and not request.path.startswith('/static/'):
            try:
                from .security import touch
                touch(request)
            except Exception:  # la page passe avant la statistique
                pass
        return response
