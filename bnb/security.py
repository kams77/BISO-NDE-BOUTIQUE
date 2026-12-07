"""Sécurité des accès : double vérification (application d'authentification, codes TOTP), codes de secours,
appareils connectés (déconnexion à distance) et alerte de connexion depuis un nouvel appareil."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from datetime import timedelta
from urllib.parse import quote

from django.contrib.sessions.models import Session
from django.utils import timezone

from . import notify, vault
from .models import UserDevice
from .services import BnbError, audit

STEP, DIGITS = 30, 6


# ---------------------------------------------------------------- TOTP (RFC 6238), compatible Google Authenticator, Microsoft Authenticator…

def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip('=')


def _key(secret):
    return base64.b32decode(secret + '=' * (-len(secret) % 8))


def code_at(secret, t=None):
    counter = int((t if t is not None else time.time()) // STEP)
    h = hmac.new(_key(secret), struct.pack('>Q', counter), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    n = (struct.unpack('>I', h[o:o + 4])[0] & 0x7FFFFFFF) % (10 ** DIGITS)
    return f'{n:0{DIGITS}d}'


def check(secret, code, t=None):
    code = (code or '').replace(' ', '').strip()
    if len(code) != DIGITS or not code.isdigit():
        return False
    now = t if t is not None else time.time()
    return any(hmac.compare_digest(code_at(secret, now + d * STEP), code) for d in (-1, 0, 1))


def uri(user, secret):
    label = quote(f'BNB:{user.label}')
    return f'otpauth://totp/{label}?secret={secret}&issuer=Boutique%20nde%20Biso&digits={DIGITS}&period={STEP}'


def secret_of(user):
    return vault.decrypt_text(user.totp_secret, f'totp:{user.pk}') if user.totp_secret else ''


def begin(user):
    """Nouvelle clé (pas encore active) : l'utilisateur la scanne puis confirme avec un premier code."""
    s = new_secret()
    user.totp_secret = vault.encrypt_text(s, f'totp:{user.pk}')
    user.totp_on = False
    user.save(update_fields=['totp_secret', 'totp_on'])
    return s


def _hash(code):
    return hashlib.sha256(code.replace('-', '').strip().lower().encode()).hexdigest()


def enable(user, code):
    s = secret_of(user)
    if not s or not check(s, code):
        raise BnbError('Code incorrect : vérifiez l’heure du téléphone et saisissez le code à 6 chiffres affiché maintenant.')
    codes = ['-'.join(secrets.token_hex(2) for _ in range(2)) for _ in range(8)]
    user.recovery = [_hash(c) for c in codes]
    user.totp_on = True
    user.save(update_fields=['totp_on', 'recovery'])
    audit(user, 'Double vérification activée', user.label, '')
    return codes


def disable(user, password):
    if not user.check_password(password or ''):
        raise BnbError('Mot de passe incorrect.')
    from .models import PlatformConfig
    if user.kind == 'admin' and PlatformConfig.cached().require_2fa_console:
        raise BnbError('La double vérification est obligatoire pour l’équipe BNB.')
    user.totp_on, user.totp_secret, user.recovery = False, '', []
    user.save(update_fields=['totp_on', 'totp_secret', 'recovery'])
    audit(user, 'Double vérification désactivée', user.label, '')


def verify(user, code):
    """Code de l'application, ou code de secours (utilisable une seule fois)."""
    if not user.totp_on:
        return True
    s = secret_of(user)
    if s and check(s, code):
        return True
    h = _hash(code or '')
    if h in (user.recovery or []):
        user.recovery = [x for x in user.recovery if x != h]
        user.save(update_fields=['recovery'])
        audit(user, 'Code de secours utilisé', user.label, f'{len(user.recovery)} restant(s)')
        return True
    return False


def required(user):
    from .models import PlatformConfig
    return user.kind == 'admin' and PlatformConfig.cached().require_2fa_console and not user.totp_on


# ---------------------------------------------------------------- appareils connectés

def remember(request, user):
    """À chaque connexion : appareil noté ; alerte SMS si c'est un nouvel appareil."""
    from .access import client_ip
    if not request.session.session_key:
        request.session.save()
    ua = (request.META.get('HTTP_USER_AGENT') or '')[:300]
    known = UserDevice.objects.filter(user=user, ua=ua).exists()
    had = UserDevice.objects.filter(user=user).exists()
    UserDevice.objects.update_or_create(session_key=request.session.session_key,
                                        defaults={'user': user, 'ua': ua, 'ip': client_ip(request)[:60], 'last_seen': timezone.now()})
    if had and not known and user.phone:
        d = UserDevice.objects.get(session_key=request.session.session_key)
        notify.send(user.phone, f'BNB : nouvelle connexion à votre accès ({d.label}) le {timezone.localtime():%d/%m/%Y à %H:%M}. '
                                'Si ce n’est pas vous, changez votre mot de passe et déconnectez cet appareil dans Sécurité du compte.', 'connexion')


def touch(request):
    """Dernière activité, notée au plus toutes les 5 minutes."""
    k = request.session.session_key
    if not k:
        return
    last = request.session.get('_seen', 0)
    if time.time() - last > 300:
        request.session['_seen'] = int(time.time())
        UserDevice.objects.filter(session_key=k).update(last_seen=timezone.now())


def devices(user):
    alive = set(Session.objects.filter(expire_date__gt=timezone.now()).values_list('session_key', flat=True))
    out = []
    for d in UserDevice.objects.filter(user=user):
        if d.session_key in alive:
            out.append(d)
        elif d.last_seen < timezone.now() - timedelta(days=30):
            d.delete()
    return out


def sign_out_device(user, device_id, current_key):
    d = UserDevice.objects.filter(user=user, pk=device_id).first()
    if not d:
        raise BnbError('Appareil introuvable.')
    if d.session_key == current_key:
        raise BnbError('C’est cet appareil : utilisez « Déconnexion ».')
    Session.objects.filter(session_key=d.session_key).delete()
    audit(user, 'Appareil déconnecté à distance', user.label, d.label)
    d.delete()


def sign_out_others(user, current_key):
    n = 0
    for d in UserDevice.objects.filter(user=user).exclude(session_key=current_key):
        Session.objects.filter(session_key=d.session_key).delete()
        d.delete()
        n += 1
    audit(user, 'Autres appareils déconnectés', user.label, str(n))
    return n


def qr_svg(text):
    from .fiscal import qr_svg as q
    return q(text, 180)
