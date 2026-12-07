"""Agrégateur de paiement Vippi.

BNB ne garde aucun argent : Vippi encaisse les paiements des clients, les garde jusqu'à la livraison,
verse la part de la boutique et la commission de BNB, et exécute les retraits.

Ce module parle à Vippi. En mode « simulation » (par défaut), aucun argent ne circule : chaque opération
réussit aussitôt avec une référence fictive. Pour le branchement réel, remplacez le contenu des fonctions
charge(), refund() et payout() par les appels à l'API Vippi ; les notifications de Vippi arrivent sur
/api/vippi/notification/ et sont vérifiées par leur signature (verify)."""
import hashlib
import hmac
import secrets

from django.conf import settings


class VippiError(Exception):
    pass


def simulated():
    return settings.VIPPI_MODE == 'simulation'


def _ref(prefix):
    return f'{prefix}-{secrets.token_hex(5).upper()}'


def charge(order):
    """Paiement Mobile Money du client : l'argent reste chez Vippi jusqu'à la livraison."""
    if simulated():
        return {'ok': True, 'ref': _ref('VP')}
    raise VippiError('Branchement Vippi réel non configuré.')


def refund(order, amount=None):
    """Remboursement du client (commande annulée, délai dépassé ou litige) ; amount : remboursement partiel."""
    if simulated():
        return {'ok': True, 'ref': _ref('VR')}
    raise VippiError('Branchement Vippi réel non configuré.')


def payout(shop, amount, operator, phone):
    """Retrait du portefeuille Vippi de la boutique vers son Mobile Money."""
    if simulated():
        return {'ok': True, 'ref': _ref('VW')}
    raise VippiError('Branchement Vippi réel non configuré.')


def recharge(shop, amount, operator):
    if simulated():
        return {'ok': True, 'ref': _ref('VC')}
    raise VippiError('Branchement Vippi réel non configuré.')


def sign(body: bytes) -> str:
    return hmac.new(settings.VIPPI_SECRET.encode(), body, hashlib.sha256).hexdigest()


def verify(body: bytes, signature: str) -> bool:
    return bool(signature) and hmac.compare_digest(sign(body), signature.strip().lower())


def shop_ref(shop):
    """Référence du portefeuille Vippi d'un établissement (fictive en simulation)."""
    h = hashlib.sha256(f'{shop.id}:{settings.VIPPI_SECRET}'.encode()).hexdigest().upper()
    return f'BNB-{h[:4]}-{h[4:8]}-{h[8:12]}'
