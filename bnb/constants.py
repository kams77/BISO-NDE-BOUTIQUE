"""Constantes métier de BNB."""
from decimal import Decimal

from .constants_gen import *  # noqa: F401,F403  (catégories, communes, coordonnées, types, rôles…)
from .constants_gen import AROLES, KYC, TYPES, VSTEPS  # noqa: F401

# ---------------------------------------------------------------- électroménager et électronique
ELTYPE = {'n': 'Électroménager et électronique', 'd': 'Marques et modèles, garantie, numéros de série (IMEI) et service après-vente.'}
TYPES = dict(TYPES, electro=ELTYPE)  # noqa: F811
ELCATS = [['electromenager', 'Gros électroménager', 'fridge'], ['petitmenager', 'Petit électroménager', 'plug'], ['tvaudio', 'TV et audio', 'tv'],
          ['telephonie', 'Téléphones et tablettes', 'phone'], ['informatique', 'Informatique', 'laptop'], ['energie', 'Énergie et solaire', 'sun'],
          ['acctech', 'Accessoires high-tech', 'plug']]
ELKINDS = [['frigo', 'Réfrigérateur, congélateur'], ['lavelinge', 'Machine à laver'], ['cuisiniere', 'Cuisinière, four'], ['microondes', 'Micro-ondes'],
           ['clim', 'Climatiseur'], ['ventilo', 'Ventilateur'], ['mixeur', 'Mixeur, bouilloire, petit appareil'], ['fer', 'Fer à repasser'],
           ['tv', 'Téléviseur'], ['enceinte', 'Enceinte, barre de son'], ['telephone', 'Téléphone, tablette'], ['ordi', 'Ordinateur portable'],
           ['ecouteurs', 'Écouteurs, casque audio'], ['groupe', 'Groupe électrogène'], ['solaire', 'Panneau solaire'], ['onduleur', 'Onduleur, batterie, stabilisateur']]
EL_KINDS = tuple(k for k, _ in ELKINDS)
BULKY_KINDS = ('frigo', 'lavelinge', 'cuisiniere', 'clim', 'groupe', 'solaire')
SERIAL_KINDS = ('telephone', 'ordi', 'tv', 'frigo', 'lavelinge', 'clim', 'groupe', 'onduleur')
CONDITIONS = [('neuf', 'Neuf'), ('reconditionne', 'Reconditionné'), ('occasion', 'Occasion')]
ALLCATS = ALLCATS + ELCATS  # noqa: F405
SECTORS = SECTORS + [  # noqa: F405
    ['electromenager', 'Électroménager', 'fridge', 'electro', 'electro', ['frigo', 'lavelinge', 'clim']],
    ['telephonie', 'Téléphones et accessoires', 'phone', 'electro', 'electro', ['telephone', 'ecouteurs', 'enceinte']],
    ['tvaudio', 'TV, son et image', 'tv', 'electro', 'electro', ['tv', 'enceinte', 'ecouteurs']],
    ['informatique', 'Informatique et bureautique', 'laptop', 'electro', 'electro', ['ordi', 'onduleur', 'telephone']],
    ['energie', 'Énergie : solaire, groupes, onduleurs', 'sun', 'electro', 'electro', ['solaire', 'groupe', 'onduleur']],
]
UNITS = UNITS + ['carton', 'lot']  # noqa: F405

# Rayons du Market
SEGMENTS = [('mode', 'Mode', 'femme, homme, enfant, wax'), ('quinc', 'Quincaillerie', 'matériaux, outillage, plomberie'),
            ('electro', 'Électro', 'électroménager, téléphones, TV, solaire')]
SEG_NAME = {k: n for k, n, _ in SEGMENTS}
TYPE_SEG = {'quincaillerie': 'quinc', 'electro': 'electro'}
SEG_CATS = {'mode': CATS[1:], 'quinc': HCATS, 'electro': ELCATS}  # noqa: F405
SEG_KINDS = {'mode': KINDS, 'quinc': HKINDS, 'electro': ELKINDS}  # noqa: F405
CAT_SEG = {c[0]: seg for seg, cs in SEG_CATS.items() for c in cs}

DEPOT = {'n': 'Dépôt / entrepôt', 'd': 'Stock central du compte : il reçoit la marchandise et la transfère vers vos boutiques. Pas de vente au public.'}
ETYPES = dict(TYPES, depot=DEPOT)
GROS_TYPES = ('grossiste', 'quincaillerie', 'electro')
HW_KINDS = ('ciment', 'barre', 'tole', 'peinture', 'cable', 'tuyau', 'marteau', 'perceuse', 'vis', 'cadenas', 'brouette', 'casque')

# Service après-vente (SAV)
SAV_STATUS = [('recu', 'Reçu en boutique'), ('reparation', 'En réparation'), ('pret', 'Prêt à rendre'), ('rendu', 'Rendu au client'),
              ('echange', 'Échangé contre un neuf'), ('refuse', 'Prise en charge refusée')]
SAV_NEXT = {'recu': ('reparation', 'echange', 'refuse'), 'reparation': ('pret', 'echange'), 'pret': ('rendu',)}
SAV_OPEN = ('recu', 'reparation', 'pret')
SAV_CLASS = {'recu': 'warn', 'reparation': 'blue', 'pret': 'ok', 'rendu': '', 'echange': 'ok', 'refuse': 'bad'}

SHOP_STATUS = [('attente', 'En attente de validation'), ('active', 'Active'), ('refusee', 'Inscription refusée'), ('suspendue', 'Suspendue par BNB')]
ORDER_STATUS = [('nouvelle', 'Nouvelle'), ('confirmee', 'Confirmée'), ('expediee', 'Expédiée'), ('livree', 'Livrée'), ('annulee', 'Annulée')]
PAY_CHOICES = [('mobile', 'Mobile Money (pawaPay)'), ('livraison', 'Paiement à la livraison'), ('retrait', 'Retrait et paiement en boutique')]
POS_PAY = [('especes', 'Espèces'), ('mobile', 'Mobile Money'), ('carte', 'Carte bancaire')]
POS_PAY_ALL = POS_PAY + [('credit', 'Crédit (à payer plus tard)'), ('avoir', 'Avoir')]
LIV_STATES = [('', '—'), ('aucun', 'Aucun livreur'), ('proposee', 'Proposée'), ('acceptee', 'Acceptée'), ('enroute', 'En route'), ('recue', 'Reçue par le client'), ('validee', 'Validée')]
ACTIVE_LIV = ('proposee', 'acceptee', 'enroute', 'recue')
OFFER_SECONDS = 180          # une mission proposée passe au livreur suivant après 3 minutes
GPS_FRESH_SECONDS = 120

WALLET_TYPES = {
    'recharge': 'Rechargement', 'retrait': 'Retrait', 'reversement': 'Crédité après livraison', 'commission': 'Commission BNB',
    'abonnement': 'Abonnement BNB', 'retenue': 'Retenue litige', 'remboursement': 'Remboursement client',
    'annulation': 'Retrait échoué : montant rendu', 'livraison': 'Frais de livraison (livreur de la boutique)',
}

# Paiements Mobile Money réels (pawaPay)
PAYMENT_KINDS = [('depot', 'Encaissement'), ('versement', 'Versement'), ('remboursement', 'Remboursement')]
PAYMENT_PURPOSES = [('commande', 'Commande Market'), ('recharge', 'Rechargement boutique'), ('retrait', 'Retrait boutique'),
                    ('livreur', 'Paiement livreur'), ('remboursement', 'Remboursement client')]
PAYMENT_STATES = [('cree', 'En préparation'), ('accepte', 'En attente'), ('en_cours', 'En cours'), ('reussi', 'Réussi'),
                  ('echoue', 'Échoué'), ('rejete', 'Refusé')]
PAYMENT_OPEN = ('cree', 'accepte', 'en_cours')
PAY_STATES = [('', '—'), ('attente', 'Paiement en attente'), ('paye', 'Payé'), ('echec', 'Paiement échoué'), ('rembourse', 'Remboursé')]

PLAN_ORDER = ('essentiel', 'pro', 'entreprise')
DEFAULT_PLANS = {
    'essentiel': {'name': 'Essentiel', 'price': Decimal('10'), 'commission': Decimal('10'), 'max_shops': 1, 'max_products': 50, 'max_users': 2, 'boosts': 1},
    'pro': {'name': 'Pro', 'price': Decimal('25'), 'commission': Decimal('8'), 'max_shops': 3, 'max_products': 500, 'max_users': 10, 'boosts': 4},
    'entreprise': {'name': 'Entreprise', 'price': Decimal('60'), 'commission': Decimal('6'), 'max_shops': 15, 'max_products': 0, 'max_users': 0, 'boosts': 15},
}

VCHK = {
    'mod': [('contenu', 'Nom, description et photos conformes à la charte BNB')],
    'fin': [('forfait', 'Forfait et prix confirmés avec le gérant'), ('vippi', 'Numéro de retrait Mobile Money vérifié'), ('momo', 'Numéro Mobile Money au nom du titulaire')],
    'adm': [('revue', 'Avis de la modération et de la finance relus')],
}
STEP_ROLE = {'mod': 'moderation', 'fin': 'finance', 'adm': 'super'}
STEP_NAME = {'mod': 'Modération', 'fin': 'Finance', 'adm': 'Administration'}
STEP_DESC = {'mod': 'Documents et contenu de la boutique', 'fin': 'Forfait, abonnement et numéro de retrait', 'adm': 'Contrôle final et activation'}
STEPS = ('mod', 'fin', 'adm')
REJECT_REASONS = ['Documents incomplets', 'Documents illisibles', 'Activité non conforme', 'Doublon d’une boutique existante', 'Numéro de retrait non vérifié', 'Forfait ou paiement non confirmé']

SHOP_ROLES = [('proprietaire', 'Propriétaire'), ('gerant', 'Gérant(e)'), ('caissier', 'Caissier(ère)')]
ADMIN_ROLES = [('super', 'Super-admin'), ('finance', 'Finance'), ('moderation', 'Modération'), ('support', 'Support client')]
ADMIN_ROLE_DESC = {
    'super': 'Accès complet à la plateforme', 'finance': 'Revenus (commissions et abonnements), paiements pawaPay, commandes',
    'moderation': 'Boutiques, validations, articles', 'support': 'Commandes, litiges, boutiques',
}

# Modules de l'Espace boutique : (clé, nom, icône, groupe, forfait minimal, types d'établissement, rôles autorisés)
ALL_SHOP_ROLES = ('proprietaire', 'gerant', 'caissier')
MGR = ('proprietaire', 'gerant')
SHOP_MODULES = [
    ('tableau', 'Tableau de bord', 'home', 'Pilotage', None, None, ALL_SHOP_ROLES),
    ('commandes', 'Commandes en ligne', 'box', 'Pilotage', None, None, ALL_SHOP_ROLES),
    ('devis', 'Devis', 'file', 'Pilotage', None, ('quincaillerie', 'electro'), ALL_SHOP_ROLES),
    ('clients', 'Clients', 'heart', 'Pilotage', 'pro', None, MGR),
    ('caisse', 'Caisse', 'till', 'Pilotage', None, None, ALL_SHOP_ROLES),
    ('cloture', 'Clôture de caisse', 'wallet', 'Pilotage', None, None, ALL_SHOP_ROLES),
    ('credits', 'Ventes à crédit', 'brief', 'Pilotage', None, None, ALL_SHOP_ROLES),
    ('retours', 'Retours et échanges', 'swap', 'Pilotage', None, None, ALL_SHOP_ROLES),
    ('articles', 'Articles et stock', 'tag', 'Catalogue', None, None, ALL_SHOP_ROLES),
    ('transferts', 'Transferts de stock', 'swap', 'Catalogue', 'pro', None, MGR),
    ('inventaire', 'Inventaire', 'layers', 'Catalogue', None, None, MGR),
    ('promos', 'Promotions', 'bolt', 'Catalogue', None, None, MGR),
    ('appro', 'Stock et fournisseurs', 'truck', 'Catalogue', None, ('quincaillerie', 'depot', 'electro'), MGR),
    ('gros', 'Prix de gros', 'layers', 'Catalogue', None, ('grossiste', 'quincaillerie', 'electro'), MGR),
    ('surmesure', 'Sur mesure', 'scissors', 'Catalogue', None, ('atelier',), ALL_SHOP_ROLES),
    ('fidelite', 'Fidélité', 'gift', 'Relation client', 'pro', None, MGR),
    ('sav', 'Garanties et SAV', 'shield', 'Relation client', None, ('electro',), ALL_SHOP_ROLES),
    ('messages', 'Messages clients', 'chat', 'Relation client', None, None, ALL_SHOP_ROLES),
    ('avis', 'Avis clients', 'star', 'Relation client', None, None, MGR),
    ('etabs', 'Mes établissements', 'store', 'Gestion', None, None, ('proprietaire',)),
    ('portefeuille', 'Portefeuille', 'wallet', 'Gestion', None, None, MGR),
    ('boost', 'Partage et boost', 'send', 'Gestion', None, None, MGR),
    ('livreurs', 'Livreurs', 'truck', 'Gestion', None, None, MGR),
    ('equipe', 'Équipe', 'team', 'Gestion', None, None, MGR),
    ('rapports', 'Rapports', 'chart', 'Gestion', 'pro', None, MGR),
    ('factures', 'Factures normalisées', 'file', 'Gestion', None, None, MGR),
    ('forfait', 'Mon forfait', 'crown', 'Gestion', None, None, ('proprietaire',)),
    ('documents', 'Documents légaux', 'folder', 'Gestion', None, None, ('proprietaire',)),
    ('parametres', 'Paramètres', 'sliders', 'Gestion', None, None, MGR),
]
DEPOT_HIDE = ('caisse', 'cloture', 'credits', 'retours', 'promos', 'factures', 'commandes', 'fidelite', 'livreurs', 'sav', 'devis', 'clients', 'gros', 'surmesure', 'messages', 'avis', 'boost',
              'rapports')

# Modules de la Console : (clé, nom, icône, groupe, rôles)
CONSOLE_MODULES = [
    ('apercu', 'Vue d’ensemble', 'home', 'Pilotage', ('super', 'finance', 'moderation', 'support')),
    ('finances', 'Finances', 'chart', 'Pilotage', ('super', 'finance')),
    ('rapports', 'Rapports et exports', 'file', 'Pilotage', ('super', 'finance')),
    ('boutiques', 'Boutiques', 'store', 'Boutiques', ('super', 'moderation', 'support')),
    ('validations', 'Validations', 'shield', 'Boutiques', ('super', 'moderation', 'finance')),
    ('abonnements', 'Abonnements', 'crown', 'Boutiques', ('super', 'finance')),
    ('demos', 'Demandes de démo', 'phone', 'Boutiques', ('super', 'moderation', 'support')),
    ('commandes', 'Commandes', 'box', 'Commerce', ('super', 'finance', 'support')),
    ('livreurs', 'Livreurs et livraisons', 'truck', 'Commerce', ('super', 'support')),
    ('boosts', 'Boosts', 'send', 'Commerce', ('super', 'support', 'finance')),
    ('litiges', 'Litiges', 'alert', 'Commerce', ('super', 'support')),
    ('articles', 'Modération des articles', 'tag', 'Commerce', ('super', 'moderation')),
    ('portefeuille', 'Paiements pawaPay', 'wallet', 'Argent', ('super', 'finance')),
    ('alertes', 'SMS et WhatsApp', 'chat', 'Système', ('super', 'support')),
    ('reglages', 'Forfaits et réglages', 'sliders', 'Système', ('super',)),
    ('equipe', 'Équipe BNB', 'team', 'Système', ('super',)),
    ('journal', 'Journal d’audit', 'file', 'Système', ('super', 'finance')),
    ('supervision', 'Supervision', 'shield', 'Système', ('super',)),
]

# Coordonnées de la carte schématique de Kinshasa
MAPB = {'lng0': 15.205, 'lng1': 15.52, 'lat0': -4.282, 'lat1': -4.462, 'W': 560, 'H': 320}
RIVER = [[-4.282, 15.205], [-4.287, 15.24], [-4.292, 15.27], [-4.293, 15.3], [-4.298, 15.33], [-4.31, 15.36], [-4.318, 15.39], [-4.312, 15.42], [-4.3, 15.46], [-4.29, 15.52]]

MKNAV = [('mode', 'femme', 'Femme'), ('mode', 'homme', 'Homme'), ('mode', 'enfant', 'Enfant'), ('mode', 'chaussures', 'Chaussures'),
         ('mode', 'accessoires', 'Accessoires'), ('mode', 'pagne', 'Pagne et wax'), ('quinc', 'materiaux', 'Matériaux'),
         ('quinc', 'outillage', 'Outillage'), ('quinc', 'plomberie', 'Plomberie'), ('quinc', 'electricite', 'Électricité'),
         ('quinc', 'peinture', 'Peinture'), ('quinc', 'visserie', 'Visserie'), ('quinc', 'securite', 'Sécurité'),
         ('electro', 'electromenager', 'Électroménager'), ('electro', 'petitmenager', 'Petit ménager'), ('electro', 'tvaudio', 'TV et audio'),
         ('electro', 'telephonie', 'Téléphones'), ('electro', 'informatique', 'Informatique'), ('electro', 'energie', 'Énergie'),
         ('electro', 'acctech', 'Accessoires tech')]
CAT_TILES = {'femme': ('robe', '#9f1239'), 'homme': ('chemise', '#1e3a8a'), 'enfant': ('tshirt', '#0e7490'), 'chaussures': ('chaussure', '#7c2d12'),
             'accessoires': ('sac', '#92400e'), 'pagne': ('pagne', '#c2410c'), 'materiaux': ('ciment', '#9ca3af'), 'outillage': ('perceuse', '#f59e0b'),
             'plomberie': ('tuyau', '#64748b'), 'electricite': ('cable', '#dc2626'), 'peinture': ('peinture', '#38bdf8'), 'visserie': ('vis', '#71717a'),
             'securite': ('casque', '#facc15'), 'electromenager': ('frigo', '#cbd5e1'), 'petitmenager': ('mixeur', '#ef4444'),
             'tvaudio': ('tv', '#1e293b'), 'telephonie': ('telephone', '#2563eb'), 'informatique': ('ordi', '#64748b'),
             'energie': ('solaire', '#1d4ed8'), 'acctech': ('ecouteurs', '#111827')}


# ---------------------------------------------------------------- devis, achats, sur mesure
QUOTE_STATUS = [('en_attente', 'En attente du client'), ('accepte', 'Accepté'), ('refuse', 'Refusé'), ('converti', 'Converti en vente')]
QUOTE_CLASS = {'en_attente': 'warn', 'accepte': 'blue', 'refuse': '', 'converti': 'ok', 'expire': 'bad'}
QUOTE_DAYS = 15
PO_STATUS = [('envoye', 'Envoyé au fournisseur'), ('recu', 'Reçu'), ('annule', 'Annulé')]
PO_CLASS = {'envoye': 'warn', 'recu': 'ok', 'annule': ''}
TAILOR_STATUS = [('mesures', 'Prise de mesures'), ('confection', 'En confection'), ('essayage', 'Essayage'), ('livree', 'Livrée')]
TAILOR_CLASS = {'mesures': 'warn', 'confection': 'blue', 'essayage': 'hot', 'livree': 'ok'}
MKEYS = [('poitrine', 'Poitrine'), ('taille', 'Taille'), ('hanches', 'Hanches'), ('epaules', 'Épaules'), ('longueur', 'Longueur'), ('manche', 'Manche')]

# ---------------------------------------------------------------- boosts
BOOST_PACKS = [('d3', 'Découverte', 3), ('w1', 'Semaine', 7), ('w2', 'Quinzaine', 14)]
BOOST_NETWORKS = [('facebook', 'Facebook'), ('instagram', 'Instagram'), ('tiktok', 'TikTok'), ('whatsapp', 'Chaîne WhatsApp BNB')]
BOOST_STATUS = [('demande', 'En attente de lancement'), ('en_cours', 'En cours'), ('termine', 'Terminé'), ('refuse', 'Refusé'), ('annule', 'Annulé')]
BOOST_CLASS = {'demande': 'warn', 'en_cours': 'ok', 'termine': '', 'refuse': 'bad', 'annule': ''}
BOOST_QUOTA = {'essentiel': 1, 'pro': 4, 'entreprise': 15}

# ---------------------------------------------------------------- litiges, signalements, démos
DREASONS = ['Colis non reçu', 'Article non conforme', 'Article endommagé', 'Autre']
TERMS_VERSION = '2026-12'     # version des conditions générales (acceptée à la commande et à l'inscription)
DISPUTE_DAYS = 14            # réclamation possible jusqu'à 14 jours après la livraison
RECOVER_PCT = 30             # part de chaque versement retenue pour rembourser un litige déjà payé à la boutique
RREASONS = ['Contrefaçon', 'Prix ou description trompeurs', 'Photos non conformes', 'Article interdit', 'Demande de paiement hors BNB', 'Autre']
BREASONS = ['Contrefaçon', 'Prix abusif', 'Description trompeuse', 'Article interdit', 'Photos non conformes']
DEMO_STATUS = [('nouvelle', 'À rappeler'), ('contactee', 'Contactée'), ('faite', 'Démo faite'), ('convertie', 'Compte ouvert'), ('perdue', 'Sans suite')]
DEMO_CLASS = {'nouvelle': 'hot', 'contactee': 'blue', 'faite': 'warn', 'convertie': 'ok', 'perdue': ''}
DSIZES = [('1', '1 établissement'), ('2-3', '2 à 3 établissements'), ('4-15', '4 à 15 établissements'), ('15+', 'Plus de 15 établissements')]
DPLAN = {'1': 'essentiel', '2-3': 'pro', '4-15': 'entreprise', '15+': 'entreprise'}
COUNTRIES = [('CD', 'République démocratique du Congo', '+243'), ('CG', 'République du Congo', '+242'), ('AO', 'Angola', '+244'),
             ('BI', 'Burundi', '+257'), ('RW', 'Rwanda', '+250'), ('UG', 'Ouganda', '+256'), ('CM', 'Cameroun', '+237'),
             ('CI', 'Côte d’Ivoire', '+225'), ('SN', 'Sénégal', '+221'), ('BE', 'Belgique', '+32'), ('FR', 'France', '+33')]


# ---------------------------------------------------------------- documents des établissements (chiffrés)
# (clé, nom, portée : « compte » = commun aux établissements, « etab » = propre à un établissement)
DOC_KINDS = [
    ('piece', 'Pièce d’identité du responsable', 'compte'),
    ('rccm', 'RCCM (registre du commerce)', 'compte'),
    ('idnat', 'Identification nationale (Id. Nat.)', 'compte'),
    ('nif', 'Numéro d’impôt (NIF)', 'compte'),
    ('patente', 'Patente ou autorisation d’exploitation', 'etab'),
    ('local', 'Bail ou titre du local', 'etab'),
    ('devanture', 'Photo de la devanture', 'etab'),
    ('autre', 'Autre document', 'compte'),
]
DOC_NAME = {k: n for k, n, _ in DOC_KINDS}
DOC_SCOPE = {k: sc for k, _, sc in DOC_KINDS}
KYC_DOCS = ('piece', 'rccm', 'idnat', 'nif')  # documents exigés pour la validation (contrôles de la modération)
DOC_STATUS = [('attente', 'À vérifier'), ('ok', 'Conforme'), ('refaire', 'À refaire'), ('remplace', 'Remplacé')]
DOC_CLASS = {'attente': 'warn', 'ok': 'ok', 'refaire': 'bad', 'remplace': ''}
DOC_VIEW_ROLES = ('super', 'moderation', 'finance')  # équipe de validation : seule à pouvoir ouvrir les documents
DOC_REVIEW_ROLES = ('super', 'moderation')
DOC_MAX_MB = 10
DOC_FORMATS = 'PDF, JPG, PNG, WEBP, HEIC, Word (DOC, DOCX) ou ODT · 10 Mo au plus'
DOC_ACCEPT = '.pdf,.jpg,.jpeg,.png,.webp,.heic,.heif,.doc,.docx,.odt,application/pdf,image/jpeg,image/png,image/webp,image/heic'

# Résumé des ventes envoyé au propriétaire (commande bnb_resumes, lancée chaque jour)
REPORT_FREQ = [('', 'Jamais'), ('jour', 'Chaque matin (ventes de la veille)'), ('semaine', 'Chaque lundi (semaine écoulée)')]


# ---------------------------------------------------------------- ventes à crédit (désactivées par défaut)
CREDIT_MODES = [('off', 'Désactivées pour toutes les boutiques'), ('choisies', 'Activées pour les boutiques choisies'),
                ('toutes', 'Activées pour toutes les boutiques')]
DEBT_STATUS = [('ouvert', 'À payer'), ('solde', 'Soldé'), ('annule', 'Annulé')]

# ---------------------------------------------------------------- caisse : clôture et dépenses
EXPENSE_CATS = [('transport', 'Transport'), ('electricite', 'Électricité'), ('carburant', 'Carburant du groupe'), ('loyer', 'Loyer'),
                ('salaires', 'Salaires et primes'), ('fournitures', 'Fournitures et emballages'), ('taxes', 'Taxes et frais'),
                ('communication', 'Crédit téléphone et Internet'), ('autre', 'Autre')]
EXPENSE_PAY = [('especes', 'Espèces (sortie de caisse)'), ('mobile', 'Mobile Money'), ('banque', 'Banque')]
CASH_ALERT = 5  # écart de caisse (en $) à partir duquel le propriétaire est prévenu

# ---------------------------------------------------------------- inventaire
ADJUST_REASONS = [('casse', 'Casse ou abîmé'), ('vol', 'Vol'), ('perte', 'Perte'), ('perime', 'Périmé'), ('erreur', 'Erreur de saisie'),
                  ('inventaire', 'Écart d’inventaire'), ('retour_fournisseur', 'Retour au fournisseur'), ('don', 'Don ou échantillon'),
                  ('trouve', 'Retrouvé')]

# ---------------------------------------------------------------- retours et avoirs
RETURN_REASONS = ['Taille ou modèle à échanger', 'Article défectueux', 'Ne correspond pas à la description', 'Client a changé d’avis', 'Autre']
RETURN_KINDS = [('avoir', 'Avoir (bon d’achat)'), ('especes', 'Remboursé en espèces'), ('mobile', 'Remboursé par Mobile Money'),
                ('echange', 'Échange immédiat')]
AVOIR_DAYS = 180
MAX_PHOTOS = 5  # photos par article, toutes facultatives (sans photo, l'article garde son dessin)

# ---------------------------------------------------------------- promotions
PROMO_KINDS = [('pct', 'Pourcentage'), ('montant', 'Montant par article'), ('lot', 'Lot (X achetés, Y offerts)')]
PROMO_CHANNELS = [('tous', 'Market et caisse'), ('market', 'Market seulement'), ('caisse', 'Caisse seulement')]

# ---------------------------------------------------------------- factures normalisées (DGI)
INVOICE_MODES = [('', 'Non assujetti à la TVA : tickets simples'), ('edef', 'Normalisation sur e-DEF (saisie des références DEF)'),
                 ('api', 'Connecteur SFE homologué (automatique, à configurer)')]
INVOICE_STATUS = [('a_normaliser', 'À normaliser'), ('normalisee', 'Normalisée'), ('annulee', 'Annulée')]
TVA_RATE = 16
