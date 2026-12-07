"""Variables communes à toutes les pages."""
from django.conf import settings

from . import constants as C
from .models import PlatformConfig


def bnb(request):
    cart = request.session.get('cart') or {}
    return {
        'cfg': PlatformConfig.cached(),
        'mknav': C.MKNAV,
        'segments': C.SEGMENTS,
        'nav_seg': '',
        'map_cfg': {'tiles': settings.MAP_TILES, 'attr': settings.MAP_ATTR, 'router': settings.MAP_ROUTER},
        'cart_count': sum(int(q) for q in cart.values()) if isinstance(cart, dict) else 0,
    }
