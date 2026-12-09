"""LivBNB Tracker : l'écran du livreur (navigateur ou application Android) et ses API."""
import json

from django.contrib import messages
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from .. import access
from .. import apk as A
from .. import constants as C
from .. import geo
from .. import services as S
from ..models import Agent, Order
from ..utils import phone9


def _mission_ctx(agent):
    S.expire_offers()
    m = S.agent_mission(agent) if agent else None
    hist = Order.objects.filter(agent=agent, liv='validee').select_related('shop').order_by('-validated_at')[:30] if agent else []
    return {'a': agent, 'm': m, 'hist': hist, 'veh': C.VEH}


def page(request):
    agent = access.current_agent(request)
    if request.method == 'POST':
        act = request.POST.get('act')
        if act == 'login':
            # numéro de téléphone + code LivBNB (gardé sous forme d'empreinte) ; aucune liste de livreurs n'est affichée
            p9 = phone9(request.POST.get('phone', ''))
            key = f'agent:{p9}'
            a = next((x for x in Agent.objects.filter(phone__endswith=p9[-4:]) if phone9(x.phone) == p9), None) if len(p9) == 9 else None
            if access.too_many(request, key) or access.too_many(request, 'agent:*'):
                messages.error(request, _('Trop d’essais : réessayez dans 10 minutes.'))
            elif not a or a.status == 'suspendu' or not a.check_code(request.POST.get('code', '')):
                access.failed(request, key)
                access.failed(request, 'agent:*')
                messages.error(request, _('Numéro ou code incorrect, ou compte suspendu.'))
            else:
                access.cleared(request, key)
                request.session.cycle_key()
                request.session['agent_id'], request.session['agent_gen'] = a.id, a.token_gen
                return redirect('bnb:livbnb')
            return redirect('bnb:livbnb')
        if not agent:
            return redirect('bnb:livbnb')
        try:
            if act == 'logout':
                Agent.objects.filter(pk=agent.pk).update(token_gen=agent.token_gen + 1, online=False)  # jeton GPS de l'application révoqué
                request.session.pop('agent_id', None)
                return redirect('bnb:livbnb')
            if act == 'paynum':
                from .. import delivery
                delivery.set_pay_number(agent, request.POST.get('phone', ''), request.POST.get('op', ''))
                messages.success(request, _('Numéro Mobile Money de vos gains enregistré.'))
                return redirect('/livbnb/?t=gains')
            if act == 'online':
                S.agent_set_online(agent, not agent.online)
                messages.success(request, 'Vous êtes en ligne : vous recevrez les missions proches.' if agent.online else 'Vous êtes hors ligne.')
            else:
                o = get_object_or_404(Order, pk=request.POST.get('id'))
                if act == 'accept':
                    S.agent_accept(agent, o)
                    messages.success(request, f'Mission acceptée : rendez-vous à la boutique {o.shop.name}.')
                elif act == 'refuse':
                    S.agent_refuse(agent, o)
                    messages.success(request, _('Mission refusée : elle passe au livreur suivant.'))
                elif act == 'take':
                    S.agent_take(agent, o)
                    messages.success(request, _('Vous avez pris la main : le client suit votre trajet en direct.'))
                elif act == 'validate':
                    P = request.POST
                    S.agent_validate(agent, o, P.get('cash') == '1', P.get('code', ''), P.get('lat'), P.get('lng'), P.get('acc'),
                                     request.FILES.get('photo'))
                    messages.success(request, _('Livraison validée : BNB a confirmé la transaction.'))
        except S.BnbError as e:
            messages.error(request, str(e))
        return redirect('bnb:livbnb' + ('' if request.GET.get('t') != 'hist' else ''))
    d = _mission_ctx(agent)
    if agent and request.GET.get('t') == 'gains':
        from .. import delivery
        from .. import pawapay
        d.update({'earn': delivery.earnings(agent), 'cash': delivery.cash_held(agent), 'cap': delivery.cfg().cod_cap,
                  'late': delivery.cash_late(agent), 'entries': agent.entries.select_related('order')[:40], 'ops': list(pawapay.PROVIDERS),
                  'stats': delivery.agent_stats(agent)})
    d.update({
        'tab': request.GET.get('t', 'mission'),
        'token': access.agent_token(agent) if agent else '',
        'apk': A.current(),
    })
    return render(request, 'bnb/livbnb/page.html', d)


def state(request):
    """Fragment de la mission, rechargé toutes les 4 secondes par l'écran du livreur."""
    agent = access.current_agent(request)
    if not agent:
        return HttpResponse('', status=401)
    return render(request, 'bnb/livbnb/_mission.html', _mission_ctx(agent))


def ping(request):
    """Vérification de l'adresse du serveur par l'application Android ; version de l'APK déposé sur le serveur."""
    d = {'bnb': True, 'app': 'Boutique nde Biso', 'livbnb': '/livbnb/'}
    info = A.current()
    if info:
        d['apk'] = {'code': info['code'], 'name': info['name'], 'url': info['url']}
    return JsonResponse(d)


@csrf_exempt
@require_POST
def position(request):
    """Position GPS envoyée par l'application Android (jeton « Bearer » remis à la connexion du livreur)."""
    auth = request.headers.get('Authorization', '')
    tok = auth[7:].strip() if auth.startswith('Bearer ') else ''
    agent = (access.agent_from_token(tok) if tok else None) or access.current_agent(request)
    if not agent:
        return JsonResponse({'error': 'login_required', 'message': 'Connectez-vous à LivBNB.'}, status=401)
    try:
        d = json.loads(request.body or b'{}')
        S.agent_position(agent, float(d.get('lat')), float(d.get('lng')), float(d.get('acc') or 0))
    except (ValueError, TypeError):
        return JsonResponse({'error': 'invalid-argument', 'message': 'Position invalide.'}, status=400)
    except S.BnbError as e:
        return JsonResponse({'error': 'invalid-argument', 'message': str(e)}, status=400)
    d = {'ok': True, 'online': agent.online, 'mission': mission_brief(agent)}
    if not tok or not access.token_recent(tok):
        d['token'] = access.agent_token(agent)  # jeton renouvelé : le suivi continue au-delà de 7 jours
    return JsonResponse(d)


def mission_brief(agent):
    """Résumé de la mission en cours pour l'application Android : notification d'une nouvelle mission, texte de suivi."""
    S.expire_offers()
    m = S.agent_mission(agent)
    if not m:
        return None
    x = geo.liv_state(m)
    return {'id': m.id, 'num': m.num, 'state': m.liv, 'shop': m.shop.name, 'commune': m.customer_commune,
            'km': round(x['km'], 1), 'text': geo.liv_txt(m, 'agent'), 'expires': C.OFFER_SECONDS if m.liv == 'proposee' else None}


def itineraire(request):
    """Itinéraire par la route entre deux points de Kinshasa (OpenRouteService, clé gardée sur le serveur)."""
    def pt(v):
        try:
            la, ln = (float(x) for x in (v or '').split(',')[:2])
        except ValueError:
            return None
        p = geo.valid_kin(la, ln)
        return {'lat': p[0], 'lng': p[1]} if p else None
    a, b = pt(request.GET.get('a')), pt(request.GET.get('b'))
    if not a or not b:
        return JsonResponse({'error': 'invalid-argument'}, status=400)
    if access.throttle(request, 'itineraire', limit=600):
        return JsonResponse({'error': 'too-many'}, status=429)
    r = geo.route(a, b)
    if not r:
        return JsonResponse({'error': 'unavailable'}, status=503)
    resp = JsonResponse(r)
    resp['Cache-Control'] = 'private, max-age=600'
    return resp


def sante(request):
    """État de santé du service (supervision externe, docker). Détails seulement avec le jeton BNB_HEALTH_TOKEN."""
    import os
    import secrets
    from .. import supervision
    h = supervision.health()
    tok = os.environ.get('BNB_HEALTH_TOKEN', '')
    full = bool(tok) and secrets.compare_digest(request.headers.get('X-Health-Token', ''), tok)
    body = h if full else {'ok': h['ok'], 'db': h['db'], 'worker': h['worker'] is not None and h['worker'] < 300}
    return JsonResponse(body, status=200 if h['ok'] else 503)

