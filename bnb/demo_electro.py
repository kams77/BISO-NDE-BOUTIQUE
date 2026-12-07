"""Démonstration du rayon Électro : un compte avec un magasin d'électroménager et une boutique de téléphones,
des ventes avec numéros de série, des garanties, une commande encombrante et des appareils au SAV."""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from . import services as S
from .models import Account, Order, Product, Sale, Shop, TeamMember, User, Variant, Warranty
from .utils import login_key

KYC_OK = {'rccm': True, 'idnat': True, 'nif': True, 'piece': True, 'tel': True}

# (boutique, nom, marque, modèle, genre, catégorie, couleur, prix, garantie, n° de série, encombrant, état, caractéristiques, versions, gros)
PRODUCTS = [
    ('s12', 'Réfrigérateur combiné 300 L', 'LG', 'GBB-300', 'frigo', 'electromenager', '#e5e7eb', 520, 24, True, True, 'neuf',
     [['Capacité', '300 L'], ['Froid', 'Ventilé, sans givre'], ['Classe énergie', 'A+'], ['Tension', '220 V']],
     [('300 L', 'Inox', 4, None), ('300 L', 'Noir', 2, 540)], None),
    ('s12', 'Congélateur coffre 200 L', 'Hisense', 'FC-26', 'frigo', 'electromenager', '#f8fafc', 380, 12, True, True, 'neuf',
     [['Capacité', '200 L'], ['Autonomie sans courant', '18 h'], ['Tension', '220 V']], [('200 L', 'Blanc', 3, None)], None),
    ('s12', 'Machine à laver 7 kg', 'Samsung', 'WW70', 'lavelinge', 'electromenager', '#f1f5f9', 450, 24, True, True, 'neuf',
     [['Capacité', '7 kg'], ['Essorage', '1 200 tours/min'], ['Programmes', '12']], [('7 kg', 'Blanc', 3, None)], None),
    ('s12', 'Climatiseur split', 'Midea', 'MSAF', 'clim', 'electromenager', '#f8fafc', 410, 12, True, True, 'neuf',
     [['Pièce', 'jusqu’à 25 m² (12 000 BTU)'], ['Gaz', 'R32'], ['Pose', 'Sur devis']], [('12 000 BTU', 'Blanc', 5, None), ('18 000 BTU', 'Blanc', 2, 560)], None),
    ('s12', 'Cuisinière 4 feux avec four', 'Binatone', 'GC-604', 'cuisiniere', 'electromenager', '#d4d4d8', 290, 12, False, True, 'neuf',
     [['Feux', '4 gaz'], ['Four', 'Électrique, 50 L']], [('60 cm', 'Inox', 3, None)], None),
    ('s12', 'Micro-ondes 20 L', 'Nasco', 'MW20', 'microondes', 'petitmenager', '#e2e8f0', 85, 12, False, False, 'neuf',
     [['Capacité', '20 L'], ['Puissance', '700 W']], [('20 L', 'Blanc', 6, None)], None),
    ('s12', 'Ventilateur sur pied', 'Nasco', 'SF-16', 'ventilo', 'petitmenager', '#38bdf8', 35, 6, False, False, 'neuf',
     [['Diamètre', '16 pouces'], ['Vitesses', '3']], [('16 pouces', 'Bleu', 12, None), ('16 pouces', 'Blanc', 8, None)], (10, Decimal('30'))),
    ('s12', 'Blender 1,5 L', 'Binatone', 'BLG-400', 'mixeur', 'petitmenager', '#ef4444', 42, 6, False, False, 'neuf',
     [['Bol', '1,5 L'], ['Puissance', '400 W']], [('1,5 L', 'Rouge', 9, None)], None),
    ('s12', 'Fer à repasser vapeur', 'Philips', 'GC1740', 'fer', 'petitmenager', '#7c3aed', 28, 12, False, False, 'neuf',
     [['Puissance', '2 000 W']], [('Unique', 'Violet', 10, None)], None),
    ('s12', 'Groupe électrogène 3,5 kVA', 'Firman', 'SPG3800', 'groupe', 'energie', '#dc2626', 690, 12, True, True, 'neuf',
     [['Puissance', '3,5 kVA'], ['Carburant', 'Essence'], ['Autonomie', '10 h à mi-charge']], [('3,5 kVA', 'Rouge', 2, None)], None),
    ('s12', 'Panneau solaire 300 W', 'Jinko', 'Tiger 300', 'solaire', 'energie', '#1e3a8a', 120, 24, False, True, 'neuf',
     [['Puissance', '300 W'], ['Type', 'Monocristallin']], [('300 W', 'Noir', 15, None)], (10, None, Decimal('8'))),
    ('s12', 'Onduleur 1 500 VA avec batterie', 'APC', 'BX1500', 'onduleur', 'energie', '#334155', 240, 12, True, False, 'neuf',
     [['Puissance', '1 500 VA'], ['Autonomie', '15 min pour un ordinateur']], [('1 500 VA', 'Noir', 4, None)], None),
    ('s13', 'Smartphone Spark 20', 'Tecno', 'Spark 20', 'telephone', 'telephonie', '#0ea5e9', 135, 12, True, False, 'neuf',
     [['Écran', '6,6 pouces'], ['Batterie', '5 000 mAh'], ['Double SIM', 'Oui']],
     [('128 Go', 'Bleu', 6, None), ('128 Go', 'Noir', 5, None), ('256 Go', 'Noir', 3, 159)], None),
    ('s13', 'Galaxy A15', 'Samsung', 'Galaxy A15', 'telephone', 'telephonie', '#111827', 185, 12, True, False, 'neuf',
     [['Écran', '6,5 pouces'], ['Batterie', '5 000 mAh']], [('128 Go', 'Noir', 4, None), ('128 Go', 'Bleu', 3, None)], None),
    ('s13', 'iPhone 12 reconditionné', 'Apple', 'iPhone 12', 'telephone', 'telephonie', '#e5e7eb', 340, 6, True, False, 'reconditionne',
     [['Batterie', '87 % de capacité'], ['Contrôle', '30 points vérifiés']], [('64 Go', 'Blanc', 2, None), ('128 Go', 'Noir', 1, 380)], None),
    ('s13', 'Ordinateur portable 15 pouces', 'HP', '15s', 'ordi', 'informatique', '#334155', 480, 12, True, False, 'neuf',
     [['Processeur', 'Intel Core i5'], ['Mémoire', '8 Go'], ['Stockage', 'SSD 512 Go']], [('8 Go · 512 Go', 'Argent', 3, None)], None),
    ('s13', 'Smart TV LED', 'Hisense', 'A4', 'tv', 'tvaudio', '#1d4ed8', 330, 12, True, True, 'neuf',
     [['Écran', 'Full HD'], ['Applications', 'YouTube, Netflix'], ['Tension', '220 V']], [('43 pouces', 'Noir', 4, None), ('55 pouces', 'Noir', 2, 470)], None),
    ('s13', 'Enceinte Bluetooth', 'JBL', 'Charge 5', 'enceinte', 'tvaudio', '#18181b', 150, 12, False, False, 'neuf',
     [['Autonomie', '20 h'], ['Étanche', 'Oui']], [('Unique', 'Noir', 5, None), ('Unique', 'Bleu', 3, None)], None),
    ('s13', 'Écouteurs sans fil', 'Oraimo', 'FreePods 4', 'ecouteurs', 'acctech', '#111827', 25, 6, False, False, 'neuf',
     [['Autonomie', '35 h avec le boîtier']], [('Unique', 'Noir', 20, None), ('Unique', 'Blanc', 12, None)], (10, Decimal('21'))),
]


def _user(password, phone, logins, **kw):
    key = login_key(phone)
    if User.objects.filter(username=key).exists():
        return None
    u = User.objects.create_user(username=key, password=password, phone=phone, **kw)
    logins.append((u.display_name, key, kw.get('role', '')))
    return u


def _vid(name, size, color):
    return Variant.objects.get(product__name=name, size=size, color=color).id


def load(password, logins):
    now = timezone.now()
    acct = Account.objects.create(id='c8', name='Électro Kin', owner='Patrick Lumbu', phone='+243 97 555 0808', plan_id='pro',
                                  paid_until=now + timedelta(days=21), created=now - timedelta(days=420),
                                  ly_on=True, ly_per=Decimal('1'), ly_block=100, ly_val=Decimal('5'))
    owner = _user(password, acct.phone, logins, kind='shop', role='proprietaire', account=acct, display_name=acct.owner)
    shops = {
        's12': Shop.objects.create(id='s12', account=acct, name='Électro Kin Gombe', type='electro', sector='electromenager', commune='Gombe',
                                   phone=acct.phone, color='#0e7c86', status='active', kyc=dict(KYC_OK), created=now - timedelta(days=420),
                                   desc='Électroménager, climatisation et énergie : grandes marques, garantie et service après-vente en boutique.'),
        's13': Shop.objects.create(id='s13', account=acct, name='Kin Phone Center', type='electro', sector='telephonie', commune='Kalamu',
                                   phone='+243 97 555 0809', color='#2c3170', status='active', kyc=dict(KYC_OK), created=now - timedelta(days=300),
                                   desc='Téléphones, ordinateurs, TV et accessoires. IMEI noté à chaque vente, réparation sur place.'),
    }
    for s in shops.values():
        TeamMember.objects.create(shop=s, name=acct.owner, role='proprietaire', phone=acct.phone, user=owner if s.id == 's12' else None)
        S.add_entry(s, 'recharge', 'Rechargement M-Pesa', Decimal('80'), ref='VC-DEMO-' + s.id.upper(), created=now - timedelta(days=60))
    cashier = _user(password, '+243 97 555 0810', logins, kind='shop', role='caissier', account=acct, shop=shops['s13'], display_name='Grâce Mbala')
    TeamMember.objects.create(shop=shops['s13'], name='Grâce Mbala', role='caissier', phone='+243 97 555 0810', user=cashier)

    for i, (sid, name, brand, model, kind, cat, color, price, wm, tracked, bulky, cond, specs, variants, gros) in enumerate(PRODUCTS):
        p = Product.objects.create(shop=shops[sid], name=name, brand=brand, model=model, kind=kind, cat=cat, color=color, price=Decimal(price),
                                   warranty_months=wm, serial_tracked=tracked, bulky=bulky, condition=cond, specs=specs, min_stock=2,
                                   created=now - timedelta(days=90 - i * 4, hours=i),
                                   gros_min=gros[0] if gros else None, gros_price=gros[1] if gros else None,
                                   gros_pct=gros[2] if gros and len(gros) > 2 else None,
                                   desc=f'{brand} {model} : {specs[0][0].lower()} {specs[0][1]}. Garantie {wm} mois en boutique.')
        for k, (size, col, qty, vp) in enumerate(variants):
            Variant.objects.create(product=p, size=size, color=col, qty=qty, price=Decimal(vp) if vp else None, position=k)

    # ventes en caisse : numéros de série notés, garanties ouvertes
    def sale(sid, lines, serials, client, phone, pay, days):
        s = S.pos_sale(shops[sid], lines, pay, client, phone, False, owner, serials=serials)
        when = now - timedelta(days=days, hours=3)
        Sale.objects.filter(pk=s.pk).update(created=when)
        Warranty.objects.filter(sale=s).update(start=timezone.localtime(when).date(), created=when)
        return s

    v_spark = _vid('Smartphone Spark 20', '128 Go', 'Bleu')
    sale('s13', [(v_spark, 1)], {v_spark: '356938104512347'}, 'Daniel N.', '+243 89 555 1205', 'mobile', 3)
    v_a15 = _vid('Galaxy A15', '128 Go', 'Noir')
    s_a15 = sale('s13', [(v_a15, 1)], {v_a15: '352611093388104'}, 'Mme Bokele', '+243 85 555 1214', 'especes', 40)
    v_wash = _vid('Machine à laver 7 kg', '7 kg', 'Blanc')
    s_wash = sale('s12', [(v_wash, 1)], {v_wash: 'WW70K2291837'}, 'Papy N.', '+243 84 555 1213', 'especes', 240)
    v_mw = _vid('Micro-ondes 20 L', '20 L', 'Blanc')
    sale('s12', [(v_mw, 1)], {}, 'Grâce M.', '+243 81 555 1201', 'especes', 420)
    v_fan = _vid('Ventilateur sur pied', '16 pouces', 'Bleu')
    sale('s12', [(v_fan, 2)], {}, '', '', 'especes', 1)

    # commande retirée en boutique : numéros notés avant la remise, garantie ouverte à la livraison
    v_spark_n = _vid('Smartphone Spark 20', '128 Go', 'Noir')
    v_pods = _vid('Écouteurs sans fil', 'Unique', 'Noir')
    o = S.place_orders([(v_spark_n, 1), (v_pods, 1)], {'name': 'Merveille K.', 'phone': '+243 84 555 1211', 'commune': 'Kalamu'}, 'retrait')[0]
    o = S.order_step(o, 'confirmee')
    it = o.items.get(name='Smartphone Spark 20')
    S.order_serials(o, {f'sn_{it.pk}': '356938104598812'})
    o = S.order_step(S.order_step(o, 'expediee'), 'livree')
    Order.objects.filter(pk=o.pk).update(created=now - timedelta(days=12), delivered_at=now - timedelta(days=11))
    Warranty.objects.filter(order=o).update(start=timezone.localdate() - timedelta(days=11))

    # commande d'un frigo payée par Mobile Money : article encombrant, seul un livreur en voiture peut la prendre
    v_frigo = _vid('Réfrigérateur combiné 300 L', '300 L', 'Inox')
    o2 = S.place_orders([(v_frigo, 1)], {'name': 'Nadine T.', 'phone': '+243 97 555 1209', 'commune': 'Kalamu', 'addr': 'Av. Victoire 112'},
                        'mobile', 'M-Pesa')[0]
    S.order_step(o2, 'confirmee')

    # service après-vente
    w_wash = Warranty.objects.get(sale=s_wash)
    r1 = S.repair_open(shops['s12'], {'problem': 'Ne vidange plus en fin de cycle.'}, owner, warranty=w_wash)
    S.repair_step(r1, 'reparation', 'Pompe de vidange commandée chez Samsung.', owner)
    r2 = S.repair_open(shops['s13'], {'name': 'Téléphone Infinix Hot 30', 'serial': '359874100023311', 'client': 'Sarah L.',
                                     'phone': '+243 81 555 1207', 'problem': 'Écran fissuré après une chute.', 'quote': '45'}, owner)
    S.repair_step(S.repair_step(r2, 'reparation', 'Écran commandé.', owner), 'pret', 'Écran remplacé, tactile testé.', owner)
    w_a15 = Warranty.objects.get(sale=s_a15)
    r3 = S.repair_open(shops['s13'], {'problem': 'Ne charge plus.'}, owner, warranty=w_a15)
    r3 = S.repair_step(S.repair_step(r3, 'reparation', '', owner), 'pret', 'Connecteur de charge remplacé.', owner)
    S.repair_step(r3, 'rendu', 'Rendu à la cliente, sans frais.', owner)
    return {'comptes': 1, 'établissements': 2, 'articles': len(PRODUCTS), 'garanties': Warranty.objects.filter(shop__account=acct).count(),
            'prises en charge SAV': 3}


def extras():
    """Boosts de démonstration : un en cours (rubrique « Sponsorisé » du Market) et une demande à lancer par l'équipe BNB."""
    from .models import Boost
    now = timezone.now()
    n = 0
    p = Product.objects.filter(pk='p01').first()
    if p and not Boost.objects.exists():
        Boost.objects.create(shop=p.shop, product=p, pack='w1', days=7, networks=['facebook', 'whatsapp'], status='en_cours',
                             start=now - timedelta(days=2), end=now + timedelta(days=5), created=now - timedelta(days=2, hours=3),
                             created_by='Chantal M.', decided_by='Sandra K. · Support client', note='Publié sur la page Facebook BNB')
        n += 1
        s6 = Shop.objects.filter(pk='s6').first()
        if s6:
            Boost.objects.create(shop=s6, product=None, pack='d3', days=3, networks=['facebook', 'tiktok'], created=now - timedelta(hours=5),
                                 created_by=s6.account.owner)
            n += 1
        s13 = Shop.objects.filter(pk='s13').first()
        g = Product.objects.filter(name='Galaxy A15').first()
        if s13 and g:
            Boost.objects.create(shop=s13, product=g, pack='w2', days=14, networks=['facebook', 'instagram', 'whatsapp'], status='en_cours',
                                 start=now - timedelta(days=1), end=now + timedelta(days=13), created=now - timedelta(days=1, hours=2),
                                 created_by='Patrick Lumbu', decided_by='Sandra K. · Support client')
            n += 1
    return {'boosts': n}
