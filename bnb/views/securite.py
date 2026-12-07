"""Sécurité du compte (Espace boutique et Console) : double vérification, codes de secours, appareils connectés,
et deuxième étape de la connexion quand la double vérification est active."""
import time

from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from .. import access, security
from ..services import BnbError

PENDING = '2fa_pending'


def start_second_step(request, user, nxt):
    """Mot de passe correct et double vérification active : on demande le code avant d'ouvrir la session."""
    request.session[PENDING] = {'uid': user.pk, 'next': nxt, 'at': int(time.time())}
    return redirect('bnb:login_code')


def finish_login(request, user, nxt=''):
    login(request, user, backend='django.contrib.auth.backends.ModelBackend')
    security.remember(request, user)
    if security.required(user):
        messages.warning(request, 'La double vérification est obligatoire pour l’équipe BNB : activez-la maintenant.')
        return redirect('bnb:securite')
    if nxt and url_has_allowed_host_and_scheme(nxt, {request.get_host()}):
        return redirect(nxt)
    return redirect('bnb:console' if user.kind == 'admin' else 'bnb:shop')


def login_code(request):
    p = request.session.get(PENDING) or {}
    if not p or time.time() - p.get('at', 0) > 300:
        request.session.pop(PENDING, None)
        messages.error(request, 'Reconnectez-vous : la demande de code a expiré.')
        return redirect('bnb:login')
    user = get_user_model().objects.filter(pk=p['uid'], is_active=True).first()
    if not user:
        return redirect('bnb:login')
    if request.method == 'POST':
        key = f'2fa:{user.pk}'
        if access.too_many(request, key):
            messages.error(request, 'Trop d’essais : réessayez dans 10 minutes.')
        elif security.verify(user, request.POST.get('code', '')):
            access.cleared(request, key)
            request.session.pop(PENDING, None)
            return finish_login(request, user, p.get('next', ''))
        else:
            access.failed(request, key)
            messages.error(request, 'Code incorrect. Saisissez le code à 6 chiffres de votre application, ou un code de secours.')
    return render(request, 'bnb/market/login_code.html', {'f': {}, 'who': user.label})


def page(request):
    u = request.user
    if not u.is_authenticated:
        return redirect('/connexion/?next=/securite/')
    codes, setup_secret = None, None
    if request.method == 'POST':
        act = request.POST.get('act')
        try:
            if act == 'begin':
                setup_secret = security.begin(u)
            elif act == 'enable':
                codes = security.enable(u, request.POST.get('code', ''))
                messages.success(request, 'Double vérification activée. Gardez les codes de secours en lieu sûr.')
            elif act == 'disable':
                security.disable(u, request.POST.get('password', ''))
                messages.success(request, 'Double vérification désactivée.')
                return redirect('bnb:securite')
            elif act == 'logout_device':
                security.sign_out_device(u, request.POST.get('id'), request.session.session_key)
                messages.success(request, 'Appareil déconnecté.')
                return redirect('bnb:securite')
            elif act == 'logout_others':
                n = security.sign_out_others(u, request.session.session_key)
                messages.success(request, f'{n} autre(s) appareil(s) déconnecté(s).')
                return redirect('bnb:securite')
        except BnbError as e:
            messages.error(request, str(e))
            if act == 'enable':
                setup_secret = security.secret_of(u)
    if setup_secret is None and not u.totp_on and u.totp_secret and request.method == 'POST':
        setup_secret = security.secret_of(u)
    uri = security.uri(u, setup_secret) if setup_secret else ''
    return render(request, 'bnb/securite.html', {
        'u': u, 'codes': codes, 'secret': setup_secret, 'qr': security.qr_svg(uri) if uri else '', 'devices': security.devices(u),
        'current': request.session.session_key, 'required': security.required(u),
        'back': '/console/' if u.kind == 'admin' else '/boutique/', 'n_recovery': len(u.recovery or []),
    })
