"""Variables communes à toutes les pages."""
from . import constants as C
from .models import PlatformConfig


def bnb(request):
    cart = request.session.get('cart') or {}
    return {
        'cfg': PlatformConfig.cached(),
        'mknav': C.MKNAV,
        'segments': C.SEGMENTS,
        'nav_seg': '',
        'cart_count': sum(int(q) for q in cart.values()) if isinstance(cart, dict) else 0,
    }
