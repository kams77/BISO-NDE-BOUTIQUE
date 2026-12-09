"""Constantes de BNB (reprises de l’interface d’origine)."""
# Fichier généré à partir de l’application JavaScript d’origine, puis complété à la main.

CATS = [['', 'Tout', ''],
 ['femme', 'Femme', 'robe'],
 ['homme', 'Homme', 'chemise'],
 ['enfant', 'Enfant', 'tshirt'],
 ['chaussures', 'Chaussures', 'chaussure'],
 ['accessoires', 'Accessoires', 'sac'],
 ['pagne', 'Pagne et wax', 'pagne']]

HCATS = [['materiaux', 'Matériaux', 'brick'],
 ['outillage', 'Outillage', 'wrench'],
 ['plomberie', 'Plomberie', 'pipe'],
 ['electricite', 'Électricité', 'bolt'],
 ['peinture', 'Peinture', 'roller'],
 ['visserie', 'Visserie et serrurerie', 'screw'],
 ['securite', 'Sécurité', 'helmet']]

ALLCATS = [['', 'Tout', ''],
 ['femme', 'Femme', 'robe'],
 ['homme', 'Homme', 'chemise'],
 ['enfant', 'Enfant', 'tshirt'],
 ['chaussures', 'Chaussures', 'chaussure'],
 ['accessoires', 'Accessoires', 'sac'],
 ['pagne', 'Pagne et wax', 'pagne'],
 ['materiaux', 'Matériaux', 'brick'],
 ['outillage', 'Outillage', 'wrench'],
 ['plomberie', 'Plomberie', 'pipe'],
 ['electricite', 'Électricité', 'bolt'],
 ['peinture', 'Peinture', 'roller'],
 ['visserie', 'Visserie et serrurerie', 'screw'],
 ['securite', 'Sécurité', 'helmet']]

HKINDS = [['ciment', 'Sac (ciment, plâtre)'],
 ['barre', 'Barres (fer à béton)'],
 ['tole', 'Tôle'],
 ['peinture', 'Pot de peinture'],
 ['cable', 'Rouleau de câble'],
 ['tuyau', 'Tuyau'],
 ['marteau', 'Outil à main'],
 ['perceuse', 'Outil électrique'],
 ['vis', 'Visserie, clous'],
 ['cadenas', 'Serrurerie'],
 ['brouette', 'Équipement de chantier'],
 ['casque', 'Équipement de sécurité']]

UNITS = ['pièce', 'sac', 'barre', 'tôle', 'seau', 'rouleau', 'boîte', 'kg', 'mètre', 'litre', 'paquet']

KINDS = [['robe', 'Robe'],
 ['chemise', 'Chemise'],
 ['tshirt', 'T-shirt'],
 ['pantalon', 'Pantalon'],
 ['jupe', 'Jupe'],
 ['costume', 'Veste ou costume'],
 ['chaussure', 'Chaussure'],
 ['sac', 'Sac'],
 ['pagne', 'Pagne']]

COMMUNES = ['Bandalungwa',
 'Barumbu',
 'Bumbu',
 'Gombe',
 'Kalamu',
 'Kasa-Vubu',
 'Kimbanseke',
 'Kinshasa',
 'Kintambo',
 'Kisenso',
 'Lemba',
 'Limete',
 'Lingwala',
 'Makala',
 'Maluku',
 'Masina',
 'Matete',
 'Mont-Ngafula',
 'Ndjili',
 'Ngaba',
 'Ngaliema',
 'Ngiri-Ngiri',
 'Nsele',
 'Selembao']

OPS = ['M-Pesa', 'Orange Money', 'Airtel Money']

POSPAY = {'especes': 'Espèces', 'mobile': 'Mobile Money', 'carte': 'Carte bancaire'}

PAY = {'livraison': 'Paiement à la livraison', 'retrait': 'Retrait et paiement en boutique', 'mobile': 'Mobile Money (pawaPay)'}

OST = {'nouvelle': 'Nouvelle', 'confirmee': 'Confirmée', 'expediee': 'Expédiée', 'livree': 'Livrée', 'annulee': 'Annulée'}

OSTC = {'nouvelle': 'hot', 'confirmee': 'blue', 'expediee': 'warn', 'livree': 'ok', 'annulee': 'bad'}

PALETTE = ['#1f3fd6', '#e2461b', '#0e7c86', '#7a3cc8', '#d9a21b', '#b3122e', '#2c3170', '#3a7d1f']

KLL = {'Bandalungwa': [-4.345, 15.284],
 'Barumbu': [-4.313, 15.327],
 'Bumbu': [-4.372, 15.292],
 'Gombe': [-4.306, 15.303],
 'Kalamu': [-4.349, 15.316],
 'Kasa-Vubu': [-4.338, 15.303],
 'Kimbanseke': [-4.43, 15.4],
 'Kinshasa': [-4.322, 15.311],
 'Kintambo': [-4.33, 15.272],
 'Kisenso': [-4.41, 15.34],
 'Lemba': [-4.392, 15.33],
 'Limete': [-4.355, 15.35],
 'Lingwala': [-4.323, 15.297],
 'Makala': [-4.384, 15.306],
 'Maluku': [-4.07, 15.56],
 'Masina': [-4.385, 15.4],
 'Matete': [-4.383, 15.346],
 'Mont-Ngafula': [-4.45, 15.27],
 'Ndjili': [-4.395, 15.382],
 'Ngaba': [-4.379, 15.32],
 'Ngaliema': [-4.36, 15.25],
 'Ngiri-Ngiri': [-4.357, 15.296],
 'Nsele': [-4.39, 15.5],
 'Selembao': [-4.385, 15.272]}

TYPES = {'detail': {'n': 'Boutique de détail', 'd': 'Caisse rapide, stock par taille et couleur.'},
 'grossiste': {'n': 'Grossiste / dépôt', 'd': 'Prix de gros selon la quantité, clients revendeurs.'},
 'atelier': {'n': 'Atelier de couture', 'd': 'Commandes sur mesure, mensurations et acomptes.'},
 'chaine': {'n': 'Chaîne / franchise', 'd': 'Point de vente d’une chaîne ou d’une franchise sous une même marque.'},
 'quincaillerie': {'n': 'Quincaillerie', 'd': 'Outillage, matériaux, plomberie, électricité ; devis et réapprovisionnement.'}}

SECTORS = [['femme', 'Mode femme', 'hanger', 'mode', 'detail', ['robe', 'jupe', 'sac']],
 ['homme', 'Mode homme', 'hanger', 'mode', 'detail', ['chemise', 'costume', 'pantalon']],
 ['enfant', 'Enfants et bébé', 'heart', 'mode', 'detail', ['tshirt', 'robe', 'chaussure']],
 ['pagne', 'Pagnes et wax', 'layers', 'mode', 'detail', ['pagne', 'robe', 'chemise']],
 ['chaussures', 'Chaussures', 'bag', 'mode', 'detail', ['chaussure', 'sac', 'chaussure']],
 ['accessoires', 'Sacs et accessoires', 'bag', 'mode', 'detail', ['sac', 'chaussure', 'pagne']],
 ['couture', 'Couture sur mesure', 'scissors', 'mode', 'atelier', ['costume', 'robe', 'chemise']],
 ['grosmode', 'Vente en gros de vêtements', 'box', 'mode', 'grossiste', ['tshirt', 'pantalon', 'chemise']],
 ['materiaux', 'Matériaux de construction', 'brick', 'quinc', 'quincaillerie', ['ciment', 'barre', 'tole']],
 ['outillage', 'Outillage', 'wrench', 'quinc', 'quincaillerie', ['perceuse', 'marteau', 'brouette']],
 ['plomberie', 'Plomberie', 'pipe', 'quinc', 'quincaillerie', ['tuyau', 'vis', 'marteau']],
 ['electricite', 'Électricité', 'bolt', 'quinc', 'quincaillerie', ['cable', 'perceuse', 'vis']],
 ['peinture', 'Peinture et déco', 'roller', 'quinc', 'quincaillerie', ['peinture', 'brouette', 'casque']],
 ['securite', 'Sécurité de chantier', 'helmet', 'quinc', 'quincaillerie', ['casque', 'brouette', 'cadenas']]]

THEMES = {'wax': {'n': 'Wax de Kin',
         'seg': 'mode',
         'd': 'Motif wax et couleurs franches, pour la mode et les pagnes.',
         'c': '#c2410c',
         'p': ['#c2410c', '#1e3a8a'],
         'bg': '#fff4ec',
         'pat': 'wax'},
 'chic': {'n': 'Boutique chic',
          'seg': 'mode',
          'd': 'Noir profond et or, pour une boutique haut de gamme.',
          'c': '#1f2937',
          'p': ['#1f2937', '#c9a227'],
          'bg': '#f7f4ec',
          'pat': 'stripes'},
 'douceur': {'n': 'Douceur',
             'seg': 'mode',
             'd': 'Rose poudré, pour les enfants, la beauté et les accessoires.',
             'c': '#be185d',
             'p': ['#be185d', '#f9a8d4'],
             'bg': '#fdf2f8',
             'pat': 'dots'},
 'fleuve': {'n': 'Fleuve',
            'seg': 'mode',
            'd': 'Bleu canard et sable, sobre et élégant.',
            'c': '#0e7c86',
            'p': ['#0e7c86', '#e9c46a'],
            'bg': '#effafa',
            'pat': 'plain'},
 'chantier': {'n': 'Chantier',
              'seg': 'quinc',
              'd': 'Jaune et noir, visible comme une palissade de chantier.',
              'c': '#a16207',
              'p': ['#eab308', '#111827'],
              'bg': '#fefce8',
              'pat': 'stripes'},
 'acier': {'n': 'Acier',
           'seg': 'quinc',
           'd': 'Gris acier et bleu, net et professionnel.',
           'c': '#475569',
           'p': ['#475569', '#2563eb'],
           'bg': '#f1f5f9',
           'pat': 'grid'},
 'brique': {'n': 'Brique',
            'seg': 'quinc',
            'd': 'Rouge brique et crème, pour les matériaux de construction.',
            'c': '#9a3412',
            'p': ['#9a3412', '#fdba74'],
            'bg': '#fff7ed',
            'pat': 'grid'},
 'vert': {'n': 'Bâtir vert',
          'seg': 'quinc',
          'd': 'Vert profond, pour l’outillage, la plomberie et le jardin.',
          'c': '#166534',
          'p': ['#166534', '#86efac'],
          'bg': '#f0fdf4',
          'pat': 'plain'}}

KYC = [['rccm', 'RCCM (registre du commerce)'],
 ['idnat', 'Identification nationale'],
 ['nif', 'Numéro d’impôt (NIF)'],
 ['piece', 'Pièce d’identité du responsable'],
 ['tel', 'Téléphone vérifié']]

REJREASONS = ['Documents incomplets',
 'Documents illisibles',
 'Activité non conforme',
 'Doublon d’une boutique existante',
 'Numéro de retrait non vérifié',
 'Forfait ou paiement non confirmé']

DREASONS = ['Colis non reçu', 'Article non conforme', 'Article endommagé', 'Autre']

RREASONS = ['Contrefaçon', 'Prix ou description trompeurs', 'Photos non conformes', 'Article interdit', 'Demande de paiement hors BNB', 'Autre']

ROLES = {'proprietaire': 'Propriétaire', 'gerant': 'Gérant(e)', 'caissier': 'Caissier(ère)'}

AROLES = {'super': {'n': 'Super-admin', 'd': 'Accès complet à la plateforme'},
 'finance': {'n': 'Finance', 'd': 'Revenus (commissions et abonnements), paiements pawaPay, commandes'},
 'moderation': {'n': 'Modération', 'd': 'Boutiques, validations, articles'},
 'support': {'n': 'Support client', 'd': 'Commandes, litiges, boutiques'}}

VEH = {'moto': ['Moto', 22], 'velo': ['Vélo', 12], 'voiture': ['Voiture', 18], 'pied': ['À pied', 5]}

VSTEPS = [{'k': 'mod', 'n': 'Modération', 'role': 'moderation', 'd': 'Documents et contenu de la boutique'},
 {'k': 'fin', 'n': 'Finance', 'role': 'finance', 'd': 'Forfait, abonnement et numéro de retrait'},
 {'k': 'adm', 'n': 'Administration', 'role': 'super', 'd': 'Contrôle final et activation'}]

VCHK = {'mod': [['contenu', 'Nom, description et photos conformes à la charte BNB']],
 'fin': [['forfait', 'Forfait et prix confirmés avec le gérant'],
         ['vippi', 'Numéro de retrait Mobile Money vérifié'],
         ['momo', 'Numéro Mobile Money au nom du titulaire']],
 'adm': [['revue', 'Avis de la modération et de la finance relus']]}

BQ = {'essentiel': 1, 'pro': 4, 'entreprise': 15}

DEFPACKS = [{'id': 'd3', 'n': 'Découverte', 'days': 3}, {'id': 'w1', 'n': 'Semaine', 'days': 7}, {'id': 'w2', 'n': 'Quinzaine', 'days': 14}]

NETS = {'facebook': 'Facebook', 'instagram': 'Instagram', 'tiktok': 'TikTok', 'whatsapp': 'Chaîne WhatsApp BNB'}
