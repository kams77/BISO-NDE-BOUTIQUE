"""Alertes SMS et WhatsApp aux clients, aux boutiques et aux livreurs : envois réels uniquement.

Fournisseurs (fichier .env) — en production, BNB refuse de démarrer sans fournisseur SMS :
- BNB_SMS_PROVIDER = africastalking ou twilio ;
- BNB_SMS_FALLBACK = second fournisseur SMS, essayé si le premier échoue (africastalking ou twilio) ;
- BNB_WHATSAPP_PROVIDER = vide (pas de WhatsApp), meta (WhatsApp Cloud API) ou twilio ;
- BNB_NOTIFY_FIRST = whatsapp (essayer WhatsApp puis SMS) ou sms.
Identifiants : BNB_AT_USERNAME, BNB_AT_API_KEY, BNB_AT_SENDER ; BNB_TWILIO_SID, BNB_TWILIO_TOKEN, BNB_TWILIO_FROM,
BNB_TWILIO_WA_FROM ; BNB_WA_TOKEN, BNB_WA_PHONE_ID, BNB_WA_TEMPLATE.

File d'envoi durable : chaque message est d'abord inscrit (Notice, état « attente »), part aussitôt en arrière-plan, et le
planificateur (bnb_worker) reprend ceux qui ont échoué (1 min, 5 min, 15 min, 1 h), puis les marque « échec » après
5 essais. Les codes de vérification partent tout de suite et ne sont jamais gardés en clair : le journal n'en garde
qu'une version masquée.
"""
import base64
import json
import logging
import threading
import urllib.parse
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from .models import Notice
from .utils import digits, fmt_money

log = logging.getLogger('bnb.notify')

MAX_TRIES = 5
RETRY = [60, 300, 900, 3600]
NONE_CONFIGURED = 'Aucun fournisseur SMS ou WhatsApp configuré : message gardé en file d’attente.'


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

SMS_PROVIDERS = ('africastalking', 'twilio')
WA_PROVIDERS = ('meta', 'twilio')


def channels():
    """Canaux réellement configurés, dans l'ordre d'essai : [(canal, fournisseur)]."""
    out = []
    wa = _cfg('WHATSAPP_PROVIDER')
    if wa in WA_PROVIDERS:
        out.append(('whatsapp', wa))
    for prov in (_cfg('SMS_PROVIDER'), _cfg('SMS_FALLBACK')):
        if prov in SMS_PROVIDERS and ('sms', prov) not in out:
            out.append(('sms', prov))
    if _cfg('NOTIFY_FIRST', 'whatsapp') == 'sms':
        out.sort(key=lambda c: c[0] != 'sms')
    return out


def configured():
    return any(ch == 'sms' for ch, _p in channels())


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
    if not j.get('sid'):
        raise RuntimeError(str(j.get('message') or j)[:280])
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


def _via(channel, provider, to, text):
    if channel == 'whatsapp':
        return _meta(to, text) if provider == 'meta' else _twilio(to, text, wa=True)
    return _africastalking(to, text) if provider == 'africastalking' else _twilio(to, text)


def _try_all(to, text):
    """Essaie chaque canal configuré : (canal, fournisseur, référence) ou lève RuntimeError avec les erreurs."""
    errors = []
    chs = channels()
    if not chs:
        raise RuntimeError(NONE_CONFIGURED)
    for ch, prov in chs:
        try:
            return ch, prov, _via(ch, prov, to, text), errors
        except Exception as e:  # réseau, identifiants, numéro refusé : canal suivant (dont le SMS de secours)
            errors.append(f'{ch}/{prov} : {e}'[:140])
            log.warning('Envoi %s/%s vers %s impossible : %s', ch, prov, to, e)
    raise RuntimeError('; '.join(errors)[:300])


def deliver(n_id):
    """Envoie un message de la file. Un seul processus le prend (réservation), les autres passent."""
    lease = timezone.now() + timedelta(minutes=5)
    if not Notice.objects.filter(pk=n_id, status='attente').update(status='envoi', next_try=lease):
        return
    n = Notice.objects.get(pk=n_id)
    try:
        ch, prov, ref, errs = _try_all(n.to, n.text)
    except RuntimeError as e:
        tries = n.tries + (0 if str(e) == NONE_CONFIGURED else 1)
        done = tries >= MAX_TRIES
        Notice.objects.filter(pk=n_id).update(status='echec' if done else 'attente', tries=tries, error=str(e)[:300],
                                              next_try=None if done else timezone.now() + timedelta(seconds=RETRY[min(tries, len(RETRY)) - 1] if tries else 600))
        return
    Notice.objects.filter(pk=n_id).update(status='envoye', channel=ch, provider=prov, ref=str(ref)[:120], error='; '.join(errs)[:300],
                                          tries=n.tries + 1, sent_at=timezone.now(), next_try=None)


def process_queue(limit=200):
    """Tâche du planificateur : reprend les envois bloqués puis envoie les messages en attente."""
    now = timezone.now()
    Notice.objects.filter(status='envoi', next_try__lt=now).update(status='attente', next_try=now)
    ids = list(Notice.objects.filter(status='attente').filter(next_try__lte=now).order_by('created').values_list('id', flat=True)[:limit])
    ids += list(Notice.objects.filter(status='attente', next_try=None).order_by('created').values_list('id', flat=True)[:limit])
    for i in dict.fromkeys(ids):
        deliver(i)
    return len(ids)


def mask_secret(text, secret):
    return text.replace(secret, '•' * len(secret)) if secret else text


def send(phone, text, event='', secret=''):
    """Inscrit un message dans la file et le fait partir ; renvoie la ligne du journal (None sans numéro valide).

    secret : code à usage unique contenu dans le texte. Le message part immédiatement (pas de file : le code ne doit
    jamais être gardé en clair) et le journal n'en garde qu'une version masquée. Vérifiez n.status == 'envoye'."""
    to = e164(phone)
    if not to or not text:
        return None
    text = text.strip()[:600]
    chs = channels()
    if secret:
        n = Notice.objects.create(channel=chs[0][0] if chs else 'sms', to=to, text=mask_secret(text, secret), event=event[:40], status='envoi',
                                  provider=chs[0][1] if chs else '', tries=1)
        try:
            ch, prov, ref, errs = _try_all(to, text)
            Notice.objects.filter(pk=n.pk).update(status='envoye', channel=ch, provider=prov, ref=str(ref)[:120], sent_at=timezone.now(),
                                                  error='; '.join(errs)[:300])
            n.status = 'envoye'
        except RuntimeError as e:
            Notice.objects.filter(pk=n.pk).update(status='echec', error=str(e)[:300])
            n.status, n.error = 'echec', str(e)[:300]
        return n
    n = Notice.objects.create(channel=chs[0][0] if chs else 'sms', to=to, text=text, event=event[:40], status='attente',
                              provider=chs[0][1] if chs else '', next_try=timezone.now(),
                              error='' if chs else NONE_CONFIGURED)
    if not chs:
        return n
    if getattr(settings, 'NOTIFY_SYNC', False):
        deliver(n.id)
        n.refresh_from_db()
    else:
        transaction.on_commit(lambda: threading.Thread(target=deliver, args=(n.id,), daemon=True).start())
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
        with translation.override(o.lang or 'fr'):
            send(o.customer_phone, _sig(_('commande {num} reçue par {shop} ({total}). Suivez-la ici :').format(
                num=o.num, shop=o.shop.name, total=fmt_money(o.amount_due)), trk), kind)
    elif kind == 'order_confirmed':
        with translation.override(o.lang or 'fr'):
            send(o.customer_phone, _sig(_('{shop} a confirmé votre commande {num}.').format(shop=o.shop.name, num=o.num)
                                        + (' ' + _('Un livreur LivBNB va être désigné.') if o.needs_delivery else ''), trk), kind)
    elif kind == 'order_cancelled':
        with translation.override(o.lang or 'fr'):
            send(o.customer_phone, _sig(_('votre commande {num} chez {shop} est annulée.').format(num=o.num, shop=o.shop.name)
                                        + (' ' + _('Votre paiement Mobile Money vous est remboursé par pawaPay.') if o.paid else '')), kind)
    elif kind == 'mission':
        a = o.agent
        send(a.phone, _sig(f'LivBNB : nouvelle mission {o.num}, {o.shop.name} → {o.customer_commune}. Répondez dans les 3 minutes dans l’application.'), kind)
    elif kind == 'liv_enroute':
        a = o.agent
        with translation.override(o.lang or 'fr'):
            send(o.customer_phone, _sig(_('votre livreur {name} ({phone}) a votre colis {num} et arrive. Suivez-le en direct :').format(
                name=a.name, phone=a.phone, num=o.num), trk), kind)
    elif kind == 'delivered':
        with translation.override(o.lang or 'fr'):
            send(o.customer_phone, _sig(_('commande {num} livrée. Merci ! Donnez votre avis sur {shop} :').format(num=o.num, shop=o.shop.name), trk), kind)
        if o.paid:
            send(o.shop.phone, _sig(f'{o.num} livrée : {fmt_money(o.total - o.commission)} crédités sur votre portefeuille BNB (retirable vers Mobile Money).'), kind)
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
        txt = f'remboursement de {fmt_money(d.refund)} par Mobile Money (pawaPay)' if d.resolution == 'rembourse' else 'réclamation non retenue'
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
    elif kind == 'payment_failed':
        with translation.override(o.lang or 'fr'):
            send(o.customer_phone, _sig(_('le paiement de votre commande {num} n’a pas abouti ({why}). La commande est annulée ; vous pouvez la refaire.').format(
                num=o.num, why=msg)), kind)
    elif kind == 'refund_done':
        p = msg
        if o:
            with translation.override(o.lang or 'fr'):
                send(o.customer_phone, _sig(_('{amount} remboursés sur votre Mobile Money pour la commande {num}.').format(
                    amount=fmt_money(p.amount), num=o.num)), kind)
    elif kind == 'payout_number':
        send(shop.phone, _sig(f'nouveau numéro de retrait enregistré pour {shop.name} : {msg}. Premier retrait possible dans 48 h. '
                              f'Si ce n’est pas vous, appelez le support BNB.'), kind)
    elif kind == 'withdrawal':
        p = msg
        send(shop.phone, _sig(f'retrait de {fmt_money(p.amount)} vers votre Mobile Money demandé pour {shop.name}.'), kind)
    elif kind == 'repair_ready':
        r = msg
        send(r.phone, _sig(f'{r.shop.name} : votre appareil {r.name} ({r.num}) est prêt. Passez le récupérer en boutique.'), kind)
    return True
