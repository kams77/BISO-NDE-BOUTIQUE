"""Constantes métier de BNB."""
from decimal import Decimal

from .constants_gen import *  # noqa: F401,F403  (catégories, communes, coordonnées, types, rôles…)
from .constants_gen import AROLES, KYC, TYPES, VSTEPS  # noqa: F401

DEPOT = {'n': 'Dépôt / entrepôt', 'd': 'Stock central du compte : il reçoit la marchandise et la transfère vers vos boutiques. Pas de vente au public.'}
ETYPES = dict(TYPES, depot=DEPOT)
GROS_TYPES = ('grossiste', 'quincaillerie')
HW_KINDS = ('ciment', 'barre', 'tole', 'peinture', 'cable', 'tuyau', 'marteau', 'perceuse', 'vis', 'cadenas', 'brouette', 'casque')

SHOP_STATUS = [('attente', 'En attente de validation'), ('active', 'Active'), ('refusee', 'Inscription refusée'), ('suspendue', 'Suspendue par BNB')]
ORDER_STATUS = [('nouvelle', 'Nouvelle'), ('confirmee', 'Confirmée'), ('expediee', 'Expédiée'), ('livree', 'Livrée'), ('annulee', 'Annulée')]
PAY_CHOICES = [('mobile', 'Mobile Money via Vippi'), ('livraison', 'Paiement à la livraison'), ('retrait', 'Retrait et paiement en boutique')]
POS_PAY = [('especes', 'Espèces'), ('mobile', 'Mobile Money'), ('carte', 'Carte bancaire')]
LIV_STATES = [('', '—'), ('aucun', 'Aucun livreur'), ('proposee', 'Proposée'), ('acceptee', 'Acceptée'), ('enroute', 'En route'), ('recue', 'Reçue par le client'), ('validee', 'Validée')]
ACTIVE_LIV = ('proposee', 'acceptee', 'enroute', 'recue')
OFFER_SECONDS = 180          # une mission proposée passe au livreur suivant après 3 minutes
SIMX = 30                    # accélération de la simulation de trajet (sans GPS)
GPS_FRESH_SECONDS = 120

WALLET_TYPES = {
    'recharge': 'Rechargement', 'retrait': 'Retrait', 'reversement': 'Versé par Vippi après livraison', 'commission': 'Commission BNB',
    'abonnement': 'Abonnement BNB', 'retenue': 'Retenue litige', 'remboursement': 'Remboursement client',
}

PLAN_ORDER = ('essentiel', 'pro', 'entreprise')
DEFAULT_PLANS = {
    'essentiel': {'name': 'Essentiel', 'price': Decimal('10'), 'commission': Decimal('10'), 'max_shops': 1, 'max_products': 50, 'max_users': 2, 'boosts': 1},
    'pro': {'name': 'Pro', 'price': Decimal('25'), 'commission': Decimal('8'), 'max_shops': 3, 'max_products': 500, 'max_users': 10, 'boosts': 4},
    'entreprise': {'name': 'Entreprise', 'price': Decimal('60'), 'commission': Decimal('6'), 'max_shops': 15, 'max_products': 0, 'max_users': 0, 'boosts': 15},
}

VCHK = {
    'mod': [('contenu', 'Nom, description et photos conformes à la charte BNB')],
    'fin': [('forfait', 'Forfait et prix confirmés avec le gérant'), ('vippi', 'Compte Vippi de la boutique vérifié'), ('momo', 'Numéro Mobile Money au nom du titulaire')],
    'adm': [('revue', 'Avis de la modération et de la finance relus')],
}
STEP_ROLE = {'mod': 'moderation', 'fin': 'finance', 'adm': 'super'}
STEP_NAME = {'mod': 'Modération', 'fin': 'Finance', 'adm': 'Administration'}
STEP_DESC = {'mod': 'Documents et contenu de la boutique', 'fin': 'Forfait, abonnement et compte Vippi', 'adm': 'Contrôle final et activation'}
STEPS = ('mod', 'fin', 'adm')
REJECT_REASONS = ['Documents incomplets', 'Documents illisibles', 'Activité non conforme', 'Doublon d’une boutique existante', 'Compte Vippi non vérifié', 'Forfait ou paiement non confirmé']

SHOP_ROLES = [('proprietaire', 'Propriétaire'), ('gerant', 'Gérant(e)'), ('caissier', 'Caissier(ère)')]
ADMIN_ROLES = [('super', 'Super-admin'), ('finance', 'Finance'), ('moderation', 'Modération'), ('support', 'Support client')]
ADMIN_ROLE_DESC = {
    'super': 'Accès complet à la plateforme', 'finance': 'Revenus (commissions et abonnements), suivi Vippi, commandes',
    'moderation': 'Boutiques, validations, articles', 'support': 'Commandes, litiges, boutiques',
}

# Modules de l'Espace boutique : (clé, nom, icône, groupe, forfait minimal, types d'établissement, rôles autorisés)
ALL_SHOP_ROLES = ('proprietaire', 'gerant', 'caissier')
MGR = ('proprietaire', 'gerant')
SHOP_MODULES = [
    ('tableau', 'Tableau de bord', 'home', 'Pilotage', None, None, ALL_SHOP_ROLES),
    ('commandes', 'Commandes en ligne', 'box', 'Pilotage', None, None, ALL_SHOP_ROLES),
    ('caisse', 'Caisse', 'till', 'Pilotage', None, None, ALL_SHOP_ROLES),
    ('articles', 'Articles et stock', 'tag', 'Catalogue', None, None, ALL_SHOP_ROLES),
    ('transferts', 'Transferts de stock', 'swap', 'Catalogue', 'pro', None, MGR),
    ('fidelite', 'Fidélité', 'gift', 'Relation client', 'pro', None, MGR),
    ('etabs', 'Mes établissements', 'store', 'Gestion', None, None, ('proprietaire',)),
    ('portefeuille', 'Portefeuille Vippi', 'wallet', 'Gestion', None, None, MGR),
    ('livreurs', 'Livreurs', 'truck', 'Gestion', None, None, MGR),
    ('equipe', 'Équipe', 'team', 'Gestion', None, None, MGR),
    ('forfait', 'Mon forfait', 'crown', 'Gestion', None, None, ('proprietaire',)),
    ('parametres', 'Paramètres', 'sliders', 'Gestion', None, None, MGR),
]
DEPOT_HIDE = ('caisse', 'commandes', 'fidelite', 'livreurs')

# Modules de la Console : (clé, nom, icône, groupe, rôles)
CONSOLE_MODULES = [
    ('apercu', 'Vue d’ensemble', 'home', 'Pilotage', ('super', 'finance', 'moderation', 'support')),
    ('boutiques', 'Boutiques', 'store', 'Boutiques', ('super', 'moderation', 'support')),
    ('validations', 'Validations', 'shield', 'Boutiques', ('super', 'moderation', 'finance')),
    ('commandes', 'Commandes', 'box', 'Commerce', ('super', 'finance', 'support')),
    ('livreurs', 'Livreurs et livraisons', 'truck', 'Commerce', ('super', 'support')),
    ('portefeuille', 'Portefeuille BNB · Vippi', 'wallet', 'Argent', ('super', 'finance')),
    ('reglages', 'Forfaits et réglages', 'sliders', 'Système', ('super',)),
    ('equipe', 'Équipe BNB', 'team', 'Système', ('super',)),
    ('journal', 'Journal d’audit', 'file', 'Système', ('super', 'finance')),
]

# Coordonnées de la carte schématique de Kinshasa
MAPB = {'lng0': 15.205, 'lng1': 15.52, 'lat0': -4.282, 'lat1': -4.462, 'W': 560, 'H': 320}
RIVER = [[-4.282, 15.205], [-4.287, 15.24], [-4.292, 15.27], [-4.293, 15.3], [-4.298, 15.33], [-4.31, 15.36], [-4.318, 15.39], [-4.312, 15.42], [-4.3, 15.46], [-4.29, 15.52]]

MKNAV = [('mode', 'femme', 'Femme'), ('mode', 'homme', 'Homme'), ('mode', 'enfant', 'Enfant'), ('mode', 'chaussures', 'Chaussures'),
         ('mode', 'accessoires', 'Accessoires'), ('mode', 'pagne', 'Pagne et wax'), ('quinc', 'materiaux', 'Matériaux'),
         ('quinc', 'outillage', 'Outillage'), ('quinc', 'plomberie', 'Plomberie'), ('quinc', 'electricite', 'Électricité'),
         ('quinc', 'peinture', 'Peinture'), ('quinc', 'visserie', 'Visserie'), ('quinc', 'securite', 'Sécurité')]
CAT_TILES = {'femme': ('robe', '#9f1239'), 'homme': ('chemise', '#1e3a8a'), 'enfant': ('tshirt', '#0e7490'), 'chaussures': ('chaussure', '#7c2d12'),
             'accessoires': ('sac', '#92400e'), 'pagne': ('pagne', '#c2410c'), 'materiaux': ('ciment', '#9ca3af'), 'outillage': ('perceuse', '#f59e0b'),
             'plomberie': ('tuyau', '#64748b'), 'electricite': ('cable', '#dc2626'), 'peinture': ('peinture', '#38bdf8'), 'visserie': ('vis', '#71717a'),
             'securite': ('casque', '#facc15')}
