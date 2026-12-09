"""Compte client du Market : connexion par code SMS ou WhatsApp, commandes, adresses, favoris, fidélité, garanties,
crédits et avoirs, préférences, téléchargement et suppression des données."""
import json
from urllib.parse import quote

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import content_disposition_header, url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from .. import access, clients, geo
from .. import constants as C
from ..models import Product
from ..services import BnbError
from ..utils import phone9


def _next(request):
    n = request.POST.get('next') or request.GET.get('next') or ''
    return n if n and url_has_allowed_host_and_scheme(n, {request.get_host()}) else ''


def home(request):
    c = clients.current(request)
    ok = clients.available()
    if not c:
        if request.method == 'POST':
            phone = request.POST.get('phone', '').strip()
            if not ok:
                messages.error(request, _('Les comptes clients s’ouvrent dès que l’envoi de SMS ou WhatsApp est branché.'))
            elif len(phone9(phone)) < 9:
                messages.error(request, _('Indiquez un numéro de téléphone valide.'))
            elif access.throttle(request, 'compte-code', 5):
                messages.error(request, _('Trop de codes demandés : réessayez dans une heure.'))
            else:
                try:
                    clients.send_code(phone)
                except BnbError as e:
                    messages.error(request, str(e))
                    return render(request, 'bnb/market/compte_login.html', {'f': {}, 'ok': ok, 'next': _next(request)})
                request.session['compte_phone'] = phone
                n = _next(request)
                return redirect('/compte/code/' + (f'?next={quote(n)}' if n else ''))
        return render(request, 'bnb/market/compte_login.html', {'f': {}, 'ok': ok, 'next': _next(request)})
    if request.method == 'POST':
        P, act = request.POST, request.POST.get('act')
        try:
            if act == 'profile':
                c.name = P.get('name', '').strip()[:160]
                c.email = P.get('email', '').strip()[:254]
                want = P.get('marketing') == '1'
                if want != c.marketing:
                    c.marketing, c.marketing_at = want, timezone.now()
                c.save()
                messages.success(request, _('Profil enregistré.'))
            elif act == 'addr':
                pos = geo.valid_kin(P.get('lat'), P.get('lng')) if P.get('lat') and P.get('lng') else None
                clients.add_address(c, P.get('label'), P.get('commune'), P.get('addr'), *(pos or (None, None)))
                messages.success(request, _('Adresse ajoutée.'))
            elif act == 'del_addr':
                c.addresses.filter(pk=P.get('id')).delete()
            elif act == 'delete':
                if P.get('confirm', '').strip().upper() != 'SUPPRIMER':
                    raise BnbError('Écrivez SUPPRIMER pour confirmer.')
                clients.delete(request, c)
                messages.success(request, _('Votre compte est supprimé. Vos commandes restent chez les boutiques pour leur comptabilité.'))
                return redirect('bnb:market')
        except BnbError as e:
            messages.error(request, str(e))
        return redirect('bnb:compte')
    orders = clients.orders(c)
    return render(request, 'bnb/market/compte.html', {
        'f': {}, 'c': c, 'orders': orders[:30], 'warranties': clients.warranties(c), 'loyalty': clients.loyalty(c), 'debts': clients.debts(c),
        'credits': clients.credits(c), 'favs': c.favorites.select_related('product__shop').prefetch_related('product__photos')[:24],
        'addresses': c.addresses.all(), 'communes': C.COMMUNES, 'tab': request.GET.get('t', 'commandes'),
        'n_orders': len(orders), 'spent': sum((o.total for o in orders if o.status == 'livree'), 0),
    })


def code(request):
    phone = request.session.get('compte_phone', '')
    if not phone:
        return redirect('bnb:compte')
    if request.method == 'POST':
        if clients.check_code(phone, request.POST.get('code', '')):
            c = clients.sign_in(request, phone)
            messages.success(request, 'Vous êtes connecté.' if c.name else 'Bienvenue ! Ajoutez votre nom pour vos prochaines commandes.')
            n = _next(request)
            return redirect(n or 'bnb:compte')
        messages.error(request, _('Code incorrect ou expiré. Vérifiez le dernier message reçu, ou demandez un nouveau code.'))
    return render(request, 'bnb/market/compte_code.html', {'f': {}, 'phone': phone, 'next': _next(request)})


@require_POST
def sign_out(request):
    clients.sign_out(request)
    messages.success(request, _('Vous êtes déconnecté de votre compte client.'))
    return redirect('bnb:market')


def donnees(request):
    c = clients.current(request)
    if not c:
        return redirect('bnb:compte')
    data = json.dumps(clients.export(c), ensure_ascii=False, indent=2)
    r = HttpResponse(data, content_type='application/json; charset=utf-8')
    r['Content-Disposition'] = content_disposition_header(True, f'mes-donnees-bnb-{timezone.localdate().isoformat()}.json')
    r['Cache-Control'] = 'no-store, private'
    return r


@require_POST
def favori(request, pid):
    c = clients.current(request)
    p = get_object_or_404(Product, pk=pid, published=True, blocked=False)
    if not c:
        messages.info(request, _('Connectez-vous à votre compte pour garder vos articles favoris.'))
        return redirect(f'/compte/?next=/a/{p.id}/')
    on = clients.toggle_favorite(c, p)
    messages.success(request, f'{p.name} ' + ('ajouté à vos favoris.' if on else 'retiré de vos favoris.'))
    return redirect(_next(request) or f'/a/{p.id}/')
