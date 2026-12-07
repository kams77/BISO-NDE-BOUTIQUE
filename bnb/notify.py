"""Alertes SMS et WhatsApp aux clients, aux boutiques et aux livreurs.

Fournisseurs (fichier .env) :
- BNB_SMS_PROVIDER = simulation (par défaut : rien n'est envoyé, tout est noté dans la Console), africastalking ou twilio ;
- BNB_WHATSAPP_PROVIDER = vide (pas de WhatsApp), meta (WhatsApp Cloud API) ou twilio ;
- BNB_NOTIFY_FIRST = whatsapp (essayer WhatsApp puis SMS) ou sms.
Identifiants : BNB_AT_USERNAME, BNB_AT_API_KEY, BNB_AT_SENDER ; BNB_TWILIO_SID, BNB_TWILIO_TOKEN, BNB_TWILIO_FROM, BNB_TWILIO_WA_FROM ;
BNB_WA_TOKEN, BNB_WA_PHONE_ID. Les envois réels partent en arrière-plan pour ne pas ralentir les pages.
"""
import base64
import json
import logging
import threading
import urllib.parse
import urllib.request

from django.conf import settings
from django.db import transaction
from django.urls import reverse

from .models import Notice
from .utils import digits, fmt_money

log = logging.getLogger('bnb.notify')


def _cfg(k, default=''):
    return getattr(settings, k, default) or default


def e164(phone):
    """« 081 234 56 78 », « +243 81 234 56 78 » → « +243812345678 » (Kinshasa par défaut)."""
    d = digits(phone)
    if d.startswith('00'):
        d = d[2:]
    if len(d) == 10 and d.startswith('0'):
        d = '243' + d[1:]
    elif len(d) == 9:
        d = '243' + d
    return '+' + d if len(d) >= 11 else ''


def link(name, *args):
    base = _cfg('PUBLIC_URL').rstrip('/')
    return base + reverse(name, args=args) if base else ''


# ---------------------------------------------------------------- fournisseurs

def _post(url, data, headers, as_json=False):
    body = json.dumps(data).encode() if as_json else urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(url, data=body, headers=dict(headers, **({'Content-Type': 'application/json'} if as_json else {})), method='POST')
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode() or '{}')


def _africastalking(to, text):
    j = _post('https://api.africastalking.com/version1/messaging',
              {'username': _cfg('AT_USERNAME'), 'to': to, 'message': text, **({'from': _cfg('AT_SENDER')} if _cfg('AT_SENDER') else {})},
              {'apiKey': _cfg('AT_API_KEY'), 'Accept': 'application/json'})
    rec = (j.get('SMSMessageData') or {}).get('Recipients') or [{}]
    if rec[0].get('status') not in ('Success', 'Sent'):
        raise RuntimeError(str((j.get('SMSMessageData') or {}).get('Message') or rec[0].get('status') or j)[:280])
    return rec[0].get('messageId', '')


def _twilio(to, text, wa=False):
    sid, tok = _cfg('TWILIO_SID'), _cfg('TWILIO_TOKEN')
    frm = _cfg('TWILIO_WA_FROM') if wa else _cfg('TWILIO_FROM')
    auth = base64.b64encode(f'{sid}:{tok}'.encode()).decode()
    j = _post(f'https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json',
              {'To': ('whatsapp:' if wa else '') + to, 'From': ('whatsapp:' if wa else '') + frm, 'Body': text}, {'Authorization': 'Basic ' + auth})
    return j.get('sid', '')


def _meta(to, text):
    """WhatsApp Cloud API. Hors d'une conversation ouverte par le client, Meta exige un modèle de message approuvé :
    BNB envoie alors le modèle BNB_WA_TEMPLATE (un paramètre : le texte) s'il est configuré."""
    tpl = _cfg('WA_TEMPLATE')
    msg = ({'type': 'template', 'template': {'name': tpl, 'language': {'code': 'fr'},
                                             'components': [{'type': 'body', 'parameters': [{'type': 'text', 'text': text[:900]}]}]}}
           if tpl else {'type': 'text', 'text': {'body': text}})
    j = _post(f'https://graph.facebook.com/v20.0/{_cfg("WA_PHONE_ID")}/messages', dict({'messaging_product': 'whatsapp', 'to': to.lstrip('+')}, **msg),
              {'Authorization': 'Bearer ' + _cfg('WA_TOKEN')}, as_json=True)
    return ((j.get('messages') or [{}])[0]).get('id', '')


def _deliver(n_id, channels):
    n = Notice.objects.get(pk=n_id)
    errors = []
    for ch in channels:
        try:
            if ch == 'whatsapp':
                prov = _cfg('WHATSAPP_PROVIDER')
                ref = _meta(n.to, n.text) if prov == 'meta' else _twilio(n.to, n.text, wa=True)
            else:
                prov = _cfg('SMS_PROVIDER')
                ref = _africastalking(n.to, n.text) if prov == 'africastalking' else _twilio(n.to, n.text)
            Notice.objects.filter(pk=n_id).update(status='envoye', channel=ch, provider=prov, ref=str(ref)[:120], error='; '.join(errors)[:300])
            return
        except Exception as e:  # réseau, identifiants, numéro refusé : on essaie le canal suivant
            errors.append(f'{ch} : {e}'[:140])
            log.warning('Envoi %s vers %s impossible : %s', ch, n.to, e)
    Notice.objects.filter(pk=n_id).update(status='echec', error='; '.join(errors)[:300])


def send(phone, text, event=''):
    """Envoie (ou simule) un message ; renvoie la ligne du journal, ou None sans numéro valide."""
    to = e164(phone)
    if not to or not text:
        return None
    text = text.strip()[:600]
    sms, wa = _cfg('SMS_PROVIDER', 'simulation'), _cfg('WHATSAPP_PROVIDER')
    channels = []
    if wa:
        channels.append('whatsapp')
    if sms and sms != 'simulation':
        channels.append('sms')
    if _cfg('NOTIFY_FIRST', 'whatsapp') == 'sms':
        channels.sort(key=lambda c: c != 'sms')
    if not channels:
        return Notice.objects.create(channel='whatsapp' if wa else 'sms', to=to, text=text, event=event[:40], status='simule', provider='simulation')
    n = Notice.objects.create(channel=channels[0], to=to, text=text, event=event[:40], status='attente', provider=_cfg('SMS_PROVIDER'))
    if getattr(settings, 'NOTIFY_SYNC', False):
        _deliver(n.id, channels)
    else:
        transaction.on_commit(lambda: threading.Thread(target=_deliver, args=(n.id, channels), daemon=True).start())
    return n


# ---------------------------------------------------------------- messages aux moments clés

def _sig(text, url=''):
    return f'BNB : {text}' + (f' {url}' if url else '')


def event(kind, **kw):
    """Point d'entrée unique : event('order_new', order=o) … Une alerte ne fait jamais échouer l'action qui l'a déclenchée."""
    try:
        return _event(kind, **kw)
    except Exception as e:
        log.exception('Alerte %s impossible : %s', kind, e)
        return None


def _event(kind, order=None, shop=None, msg=None, dispute=None, agent=None, boost=None):
    o = order
    trk = link('bnb:track')
    if kind == 'order_new':
        send(o.shop.phone, _sig(f'nouvelle commande {o.num} de {fmt_money(o.total)} ({o.customer_name}, {o.customer_commune}). Confirmez-la dans votre Espace boutique.'), kind)
        send(o.customer_phone, _sig(f'commande {o.num} reçue par {o.shop.name} ({fmt_money(o.total)}). Suivez-la ici :', trk), kind)
    elif kind == 'order_confirmed':
        send(o.customer_phone, _sig(f'{o.shop.name} a confirmé votre commande {o.num}.' + (' Un livreur LivBNB va être désigné.' if o.needs_delivery else ''), trk), kind)
    elif kind == 'order_cancelled':
        send(o.customer_phone, _sig(f'votre commande {o.num} chez {o.shop.name} est annulée.' + (' Vippi vous rembourse.' if o.paid else '')), kind)
    elif kind == 'mission':
        a = o.agent
        send(a.phone, _sig(f'LivBNB : nouvelle mission {o.num}, {o.shop.name} → {o.customer_commune}. Répondez dans les 3 minutes dans l’application.'), kind)
    elif kind == 'liv_enroute':
        a = o.agent
        send(o.customer_phone, _sig(f'votre livreur {a.name} ({a.phone}) a votre colis {o.num} et arrive. Suivez-le en direct :', trk), kind)
    elif kind == 'delivered':
        send(o.customer_phone, _sig(f'commande {o.num} livrée. Merci ! Donnez votre avis sur {o.shop.name} :', trk), kind)
        if o.paid:
            send(o.shop.phone, _sig(f'{o.num} livrée : Vippi a versé {fmt_money(o.total - o.commission)} dans votre portefeuille.'), kind)
    elif kind == 'question':
        p = msg.product
        send(shop.phone, _sig(f'question de {msg.cname}' + (f' sur « {p.name} »' if p else '') + f' : « {msg.text[:200]} ». Répondez dans Messages clients.'), kind)
    elif kind == 'reply':
        send(msg.cphone, _sig(f'{msg.shop.name} vous répond : « {msg.text[:300]} »', trk), kind)
    elif kind == 'dispute_open':
        d = dispute
        send(d.shop.phone, _sig(f'réclamation sur {d.order.num} ({d.reason}). Répondez au support dans Commandes en ligne.'), kind)
    elif kind == 'dispute_closed':
        d = dispute
        txt = f'remboursement de {fmt_money(d.refund)} par Vippi' if d.resolution == 'rembourse' else 'réclamation non retenue'
        send(d.phone, _sig(f'décision sur votre réclamation {d.order.num} : {txt}. {d.note}'[:400]), kind)
        send(d.shop.phone, _sig(f'décision du support sur {d.order.num} : {txt}.'), kind)
    elif kind == 'shop_active':
        send(shop.phone, _sig(f'{shop.name} est validée et visible sur le Market. Bienvenue ! Le premier mois est offert.'), kind)
    elif kind == 'boost_live':
        b = boost
        send(b.shop.phone, _sig(f'votre boost « {b.target_name} » est lancé pour {b.days} jours.'), kind)
    elif kind == 'doc_refaire':
        d = msg
        send(shop.phone, _sig(f'document à refaire pour {shop.name} : {d.kind_name} ({d.note}). Envoyez-le à nouveau dans Documents légaux de votre Espace boutique.'[:400]), kind)
    elif kind == 'resume':
        send(shop.phone, _sig(msg[:600]), kind)
    elif kind == 'repair_ready':
        r = msg
        send(r.phone, _sig(f'{r.shop.name} : votre appareil {r.name} ({r.num}) est prêt. Passez le récupérer en boutique.'), kind)
    return True
