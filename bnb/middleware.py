"""En-têtes de sécurité ajoutés à chaque page : politique de contenu (CSP) et permissions du navigateur."""
from urllib.parse import urlparse

from django.conf import settings


def _origin(url):
    u = urlparse((url or '').replace('{s}', 'a').replace('{z}', '0').replace('{x}', '0').replace('{y}', '0'))
    return f'{u.scheme}://{u.netloc}' if u.scheme in ('http', 'https') and u.netloc else ''


def build_csp():
    tiles, router = _origin(settings.MAP_TILES), _origin(settings.MAP_ROUTER)
    tile_hosts = tiles
    if 'tile.openstreetmap.org' in tiles:
        tile_hosts = 'https://*.tile.openstreetmap.org https://tile.openstreetmap.org'
    parts = {
        'default-src': "'self'",
        'script-src': "'self'",
        # styles en ligne : couleurs des boutiques, hauteurs des graphiques, cartes Leaflet
        'style-src': "'self' 'unsafe-inline' https://fonts.googleapis.com",
        'font-src': "'self' https://fonts.gstatic.com data:",
        'img-src': f"'self' data: blob: {tile_hosts}".strip(),
        'connect-src': f"'self' {router}".strip(),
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
