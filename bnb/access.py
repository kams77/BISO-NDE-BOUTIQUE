"""Contrôle d'accès : Espace boutique, Console, LivBNB."""
from functools import wraps

from django.contrib import messages
from django.core import signing
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.urls import reverse

from . import constants as C
from .models import Agent, Shop

MAX_TRIES = 6           # essais de connexion avant blocage temporaire
BLOCK_SECONDS = 600


def client_ip(request):
    """Adresse du visiteur. Derrière le proxy HTTPS (Caddy), la vraie adresse est la dernière ajoutée à
    X-Forwarded-For par le proxy de confiance (BNB_TRUSTED_PROXIES) ; un visiteur ne peut pas la falsifier."""
    from django.conf import settings
    n = getattr(settings, 'TRUSTED_PROXIES', 0)
    if n:
        hops = [x.strip() for x in request.META.get('HTTP_X_FORWARDED_FOR', '').split(',') if x.strip()]
        if len(hops) >= n:
            return hops[-n][:45]
    return request.META.get('REMOTE_ADDR', '')


def too_many(request, key):
    return cache.get(f'login:{client_ip(request)}:{key}', 0) >= MAX_TRIES


def failed(request, key):
    k = f'login:{client_ip(request)}:{key}'
    cache.set(k, cache.get(k, 0) + 1, BLOCK_SECONDS)


def throttle(request, key, limit=5, seconds=3600):
    """Formulaires publics (questions, avis, réclamations, signalements, démos) : au plus limit envois par heure et par adresse."""
    k = f'form:{client_ip(request)}:{key}'
    n = cache.get(k, 0)
    if n >= limit:
        return True
    cache.set(k, n + 1, seconds)
    return False


def cleared(request, key):
    cache.delete(f'login:{client_ip(request)}:{key}')


# ---------------------------------------------------------------- Espace boutique

def shop_modules(shop, user):
    """Modules visibles dans le menu, avec leur état (accessible, verrouillé par le forfait)."""
    rank = shop.account.plan.rank
    out = []
    for key, name, ic, group, plan, types, roles in C.SHOP_MODULES:
        if shop.is_depot and key in C.DEPOT_HIDE:
            continue
        if types and shop.type not in types:
            continue
        if user.role not in roles:
            continue
        if key == 'credits' and not shop.credit_active():
            continue  # ventes à crédit : invisibles tant que le super-admin ne les a pas activées
        need = plan and rank < C.PLAN_ORDER.index(plan)
        out.append({'key': key, 'name': name, 'icon': ic, 'group': group, 'locked': bool(need), 'plan': plan})
    return out


def current_shop(request):
    user = request.user
    shops = user.shops_allowed().select_related('account__plan')
    sid = request.session.get('shop_id')
    shop = shops.filter(pk=sid).first() if sid else None
    return shop or shops.first()


def shop_view(module):
    """Vue de l'Espace boutique : utilisateur boutique connecté, établissement courant, module permis."""
    def deco(fn):
        @wraps(fn)
        def wrapper(request, *a, **kw):
            u = request.user
            if not u.is_authenticated:
                return redirect(reverse('bnb:login') + '?espace=boutique&next=' + request.path)
            if u.kind != 'shop':
                messages.error(request, 'Ce compte n’a pas accès à l’Espace boutique.')
                return redirect('bnb:console')
            shop = current_shop(request)
            if not shop:
                messages.error(request, 'Aucun établissement n’est rattaché à ce compte.')
                return redirect('bnb:market')
            mods = shop_modules(shop, u)
            m = next((x for x in mods if x['key'] == module), None)
            if module and not m:
                return redirect('bnb:shop_module', module='tableau')
            request.shop = shop
            request.modules = mods
            request.module = m
            if m and m['locked'] and request.method == 'POST':
                messages.error(request, 'Ce module n’est pas inclus dans votre forfait.')
                return redirect('bnb:shop_module', module=module)
            return fn(request, shop, *a, **kw)
        return wrapper
    return deco


def can_write(request, shop):
    if not shop.writable():
        messages.error(request, 'Consultation seule : réglez l’abonnement pour modifier les données.')
        return False
    return True


# ---------------------------------------------------------------- Console

def console_modules(user):
    return [{'key': k, 'name': n, 'icon': i, 'group': g, 'allowed': user.role in r} for k, n, i, g, r in C.CONSOLE_MODULES]


def console_view(module):
    def deco(fn):
        @wraps(fn)
        def wrapper(request, *a, **kw):
            u = request.user
            if not u.is_authenticated:
                return redirect(reverse('bnb:login') + '?espace=console&next=' + request.path)
            if u.kind != 'admin':
                messages.error(request, 'Ce compte n’a pas accès à la Console BNB.')
                return redirect('bnb:shop')
            from . import security
            if security.required(u):
                messages.warning(request, 'La double vérification est obligatoire pour l’équipe BNB : activez-la pour ouvrir la Console.')
                return redirect('bnb:securite')
            mods = console_modules(u)
            m = next((x for x in mods if x['key'] == module), None)
            request.modules = mods
            request.module = m
            if m and not m['allowed']:
                roles = next(rr for k, n, i, g, rr in C.CONSOLE_MODULES if k == module)
                return render(request, 'bnb/console/locked.html', {'m': m, 'roles': [dict(C.ADMIN_ROLES)[r] for r in roles]})
            return fn(request, *a, **kw)
        return wrapper
    return deco


# ---------------------------------------------------------------- LivBNB

def current_agent(request):
    aid = request.session.get('agent_id')
    if not aid:
        return None
    a = Agent.objects.filter(pk=aid).first()
    if not a or a.status == 'suspendu' or request.session.get('agent_gen', a.token_gen) != a.token_gen:
        request.session.pop('agent_id', None)
        return None
    return a


TOKEN_SALT = 'livbnb-position'


def agent_token(agent):
    """Jeton remis à l'application Android pour envoyer la position du livreur (valable 7 jours)."""
    return signing.dumps({'a': agent.id, 'g': agent.token_gen}, salt=TOKEN_SALT)


def token_recent(token, hours=24):
    """Jeton émis il y a moins de `hours` heures : au-delà, l'application en reçoit un nouveau avec la réponse."""
    try:
        signing.loads(token, salt=TOKEN_SALT, max_age=hours * 3600)
        return True
    except signing.BadSignature:
        return False


def agent_from_token(token):
    try:
        d = signing.loads(token, salt=TOKEN_SALT, max_age=7 * 24 * 3600)
    except signing.BadSignature:
        return None
    a = Agent.objects.filter(pk=d.get('a')).first()
    if not a or a.status == 'suspendu' or d.get('g', 0) != a.token_gen:  # déconnecté ou code changé : jeton révoqué
        return None
    return a


def shops_of(user):
    return user.shops_allowed() if user.is_authenticated and user.kind == 'shop' else Shop.objects.none()
