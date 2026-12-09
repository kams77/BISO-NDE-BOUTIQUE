"""Réglages indispensables d'un serveur en ligne (BNB_ENV=production) : sans eux, BNB refuse de démarrer.

Rien n'est simulé : sans compte pawaPay, sans fournisseur SMS ou sans clés de chiffrement, la plateforme ne peut pas
fonctionner honnêtement en production. Le message d'erreur liste ce qui manque."""
from django.conf import settings


def problems():
    s = settings
    out = []
    if s.DEBUG:
        out.append('BNB_DEBUG doit valoir 0 en production.')
    import os
    if not os.environ.get('BNB_SECRET_KEY'):
        out.append('BNB_SECRET_KEY manquante (clé secrète longue et aléatoire).')
    if not (os.environ.get('BNB_DOMAIN') or os.environ.get('BNB_ALLOWED_HOSTS')):
        out.append('BNB_DOMAIN manquant (nom de domaine du site).')
    if not s.HTTPS:
        out.append('BNB_HTTPS=1 obligatoire en production (cookies sécurisés, HSTS).')
    if not s.PAWAPAY_TOKEN:
        out.append('BNB_PAWAPAY_TOKEN manquant : jeton d’API du compte marchand pawaPay de BNB.')
    elif s.PAWAPAY_ENV != 'production':
        out.append('BNB_PAWAPAY_ENV doit valoir production (le bac à sable pawaPay ne déplace pas d’argent réel).')
    if s.SMS_PROVIDER not in ('africastalking', 'twilio'):
        out.append('BNB_SMS_PROVIDER manquant : africastalking ou twilio.')
    for prov in (s.SMS_PROVIDER, s.SMS_FALLBACK):
        if prov == 'africastalking' and not (s.AT_USERNAME and s.AT_API_KEY):
            out.append('BNB_AT_USERNAME et BNB_AT_API_KEY manquants (Africa’s Talking).')
        if prov == 'twilio' and not (s.TWILIO_SID and s.TWILIO_TOKEN and s.TWILIO_FROM):
            out.append('BNB_TWILIO_SID, BNB_TWILIO_TOKEN et BNB_TWILIO_FROM manquants (Twilio).')
    if not s.DOCS_KEYS:
        out.append('BNB_DOCS_KEY manquante (chiffrement des documents : python manage.py bnb_cle_documents).')
    if not s.BACKUP_KEY:
        out.append('BNB_BACKUP_KEY manquante (chiffrement des sauvegardes : python manage.py bnb_cle_documents --sauvegarde).')
    return list(dict.fromkeys(out))


def warnings():
    s = settings
    out = []
    if not s.MAPTILER_KEY:
        out.append('BNB_MAPTILER_KEY absente : les cartes restent en plan schématique.')
    if not s.ORS_KEY:
        out.append('BNB_ORS_KEY absente : pas d’itinéraire par la route sur les cartes.')
    if not s.S3_BACKUP_BUCKET:
        out.append('BNB_S3_BACKUP_BUCKET absent : les sauvegardes restent sur le serveur seulement.')
    if not (s.VAPID_PUBLIC and s.VAPID_PRIVATE):
        out.append('Clés BNB_VAPID_* absentes : pas de notifications sur les téléphones (python manage.py bnb_cles_push).')
    if not s.ALERT_PHONES:
        out.append('BNB_ALERT_PHONES absent : personne ne reçoit les alertes techniques par SMS.')
    return out
