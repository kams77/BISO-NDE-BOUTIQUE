"""Captures d'écran du guide d'utilisation de BNB (clients, boutiques, livreurs, équipe BNB).

À lancer avec un serveur de démonstration démarré (python manage.py runserver 127.0.0.1:8000, après bnb_demo) :
    python tools/manuel/captures.py [dossier]
Les captures (JPEG) vont dans le dossier indiqué (manuel-captures par défaut), avec captures.json (titre de chaque capture).
"""
import json
import os
import sys
import time
from datetime import timedelta

sys.path.insert(0, os.getcwd())
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'bnb_site.settings')
os.environ['DJANGO_ALLOW_ASYNC_UNSAFE'] = 'true'  # Playwright (synchrone) tourne dans une boucle asyncio
import django  # noqa: E402

django.setup()

from django.contrib.sessions.backends.db import SessionStore  # noqa: E402
from django.utils.timezone import now  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from django.contrib.auth.hashers import make_password  # noqa: E402

from bnb import security  # noqa: E402
from bnb import services as S  # noqa: E402
from bnb.models import Agent, Customer, Order, PlatformConfig, Product, Sale, Shop, User  # noqa: E402
from bnb.utils import login_key, phone9  # noqa: E402

BASE = 'http://127.0.0.1:8000'
OUT = sys.argv[1] if len(sys.argv) > 1 else 'manuel-captures'
PW = 'Kin2026!demo'
DESK = {'viewport': {'width': 1366, 'height': 800}, 'device_scale_factor': 1}
MOB = {'viewport': {'width': 390, 'height': 844}, 'device_scale_factor': 2, 'is_mobile': True, 'has_touch': True,
       'user_agent': 'Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36'}
INFO = {}
TOTP = {}
ERRORS = []


def log(*a):
    print('CAPTURE', *a, flush=True)


# ---------- préparation des données de démonstration ----------

def prepare():
    cfg = PlatformConfig.get()
    cfg.credit_mode = 'toutes'  # module « Ventes à crédit » visible pour la capture
    cfg.save()
    s1 = Shop.objects.get(pk='s1')
    a = Agent.objects.exclude(status='suspendu').filter(owner='bnb').order_by('name').first()
    Agent.objects.filter(pk=a.pk).update(online=True, code=make_password('123456'), vehicle='moto', lat=-4.3105, lng=15.3010, gps_at=now(), acc=8)
    # double vérification obligatoire pour l'équipe BNB : clé TOTP de démonstration pour les captures de la Console
    for u in User.objects.filter(kind='admin', totp_on=False):
        security.begin(u)
        u.refresh_from_db()
        security.enable(u, security.code_at(security.secret_of(u)))
        TOTP[u.username] = security.secret_of(User.objects.get(pk=u.pk))
    Order.objects.filter(agent=a, liv__in=['proposee', 'acceptee', 'enroute', 'recue']).update(liv='aucun', agent=None)
    o = (Order.objects.filter(shop=s1, status='confirmee').exclude(liv__in=['proposee', 'acceptee', 'enroute', 'recue', 'validee']).first()
         or Order.objects.filter(status='confirmee').exclude(liv__in=['proposee', 'acceptee', 'enroute', 'recue', 'validee']).first())
    Order.objects.filter(pk=o.pk).update(agent=a, liv='proposee', offered_at=now() + timedelta(minutes=30))
    o.refresh_from_db()
    a.refresh_from_db()
    S.agent_accept(a, o)
    o.refresh_from_db()
    S.agent_take(a, o)
    o.refresh_from_db()
    c, _ = Customer.objects.get_or_create(phone=login_key(o.customer_phone), defaults={'name': o.customer_name})
    INFO.update(agent=a.id, agent_phone=a.phone, agent_name=a.name, order=o.id, num=o.num, tel=o.customer_phone, customer=c.id,
                galaxy=Product.objects.get(name='Galaxy A15').id, sale=Sale.objects.filter(shop=s1).order_by('-created').first().id)
    log('préparation', INFO)
    return o


def client_cookie():
    s = SessionStore()
    s['client_id'] = INFO['customer']
    s['verified'] = [phone9(INFO['tel'])]
    s['track'] = INFO['tel']
    s.create()
    return [{'name': 'sessionid', 'value': s.session_key, 'domain': '127.0.0.1', 'path': '/'}]


# ---------- prise de vue ----------

def settle(page, wait=1.2):
    try:
        page.wait_for_load_state('networkidle', timeout=8000)
    except Exception:
        pass
    time.sleep(wait)


def shot(page, name, title, url=None, scroll=None, element=None, height=None, wait=1.2, js=None):
    try:
        if url:
            page.goto(BASE + url, wait_until='domcontentloaded', timeout=30000)
        settle(page, wait)
        path = f'{OUT}/{name}.jpg'
        if element:
            loc = page.locator(element).first
            loc.scroll_into_view_if_needed(timeout=5000)
            time.sleep(0.6)
            loc.screenshot(path=path, type='jpeg', quality=82)
        else:
            if scroll:
                page.locator(scroll).first.evaluate("e => { const y = e.getBoundingClientRect().top + window.scrollY - 70; window.scrollTo(0, Math.max(0, y)); }")
                time.sleep(0.8)
            else:
                page.evaluate('window.scrollTo(0, 0)')
            if js:
                page.evaluate(js)
                time.sleep(0.6)
            if height:
                # fenêtre agrandie à la hauteur voulue : barres fixes (menu du bas, barre latérale) à leur place
                vw, vh = page.viewport_size['width'], page.viewport_size['height']
                page.set_viewport_size({'width': vw, 'height': height})
                time.sleep(0.8)
                if scroll:
                    page.locator(scroll).first.evaluate("e => { const y = e.getBoundingClientRect().top + window.scrollY - 70; window.scrollTo(0, Math.max(0, y)); }")
                    time.sleep(0.5)
                page.screenshot(path=path, type='jpeg', quality=82)
                page.set_viewport_size({'width': vw, 'height': vh})
            else:
                page.screenshot(path=path, type='jpeg', quality=82)
        INFO.setdefault('captures', {})[name] = title
        log('ok', name, page.url)
    except Exception as e:  # noqa: BLE001 - une capture ratée ne doit pas arrêter les autres
        ERRORS.append(f'{name}: {type(e).__name__}: {str(e)[:200]}')
        log('ÉCHEC', name, type(e).__name__, str(e)[:200])


def login(page, phone, espace='boutique'):
    page.goto(f'{BASE}/connexion/?espace={espace}', wait_until='domcontentloaded')
    page.fill('input[name=login]', phone)
    page.fill('input[name=password]', PW)
    page.locator('input[name=password]').press('Enter')
    page.wait_for_load_state('domcontentloaded')
    if '/connexion/code/' in page.url and login_key(phone) in TOTP:  # double vérification de l'équipe BNB
        page.fill('input[name=code]', security.code_at(TOTP[login_key(phone)]))
        page.locator('input[name=code]').press('Enter')
        page.wait_for_load_state('domcontentloaded')
    settle(page, 0.5)
    log('connexion', phone, '→', page.url)


def post_form(page, url, data):
    """Envoie un formulaire avec le jeton CSRF de la session du navigateur."""
    token = next((c['value'] for c in page.context.cookies() if c['name'] == 'csrftoken'), '')
    return page.request.post(BASE + url, form=data, headers={'X-CSRFToken': token, 'Referer': BASE + url})


def main():
    os.makedirs(OUT, exist_ok=True)
    o = prepare()
    with sync_playwright() as pw:
        br = pw.chromium.launch()

        # ===== Clients (Market) =====
        d = br.new_context(**DESK, locale='fr-FR')
        p = d.new_page()
        shot(p, 'c01_accueil', 'Market : page d’accueil (ordinateur)', '/', height=1100)
        shot(p, 'c05_article_galerie', 'Fiche article avec galerie de photos', f'/a/{INFO["galaxy"]}/', height=900)
        shot(p, 'c06_article_boutique', 'Fiche article : bloc « Vendu par » (la boutique en détail)', '/a/p01/', element='#boutique', wait=3)
        shot(p, 'c08_article_avis', 'Fiche article : avis et questions', '/a/p01/', scroll='.pextra', height=900)
        shot(p, 'c09_vitrine', 'Vitrine d’une boutique', '/b/s1/', height=1100, wait=3)
        shot(p, 'c14_suivi_carte', 'Suivre une commande : le livreur sur la carte (ordinateur)', f'/suivi/?tel={INFO["tel"]}', height=1100, wait=4)
        shot(p, 'c17_confidentialite', 'Vos données personnelles', '/confidentialite/', height=1000)
        shot(p, 'c18_vendre', 'Vendre sur BNB : demande de démonstration', '/demo/', height=1000)
        d.close()

        m = br.new_context(**MOB, locale='fr-FR')
        p = m.new_page()
        shot(p, 'c02_accueil_mobile', 'Market sur téléphone', '/')
        shot(p, 'c03_catalogue', 'Catalogue : recherche et filtres', '/articles/?seg=mode&sort=asc')
        shot(p, 'c04_article', 'Fiche article sur téléphone', '/a/p01/')
        shot(p, 'c07_article_achat', 'Fiche article : taille, quantité et ajout au panier', '/a/p01/', scroll='form.buy')
        shot(p, 'c07b_article_details', 'Fiche article : détails de l’article', '/a/p01/', scroll='.pdetails')
        shot(p, 'c07c_article_boutique_mobile', 'Fiche article : la boutique en détail (téléphone)', '/a/p01/', scroll='#boutique')
        # panier puis commande
        p.goto(BASE + '/a/p01/')
        vid = p.locator('form.buy input[name=v]:not([disabled])').first.get_attribute('value')
        r = post_form(p, '/panier/', {'act': 'add', 'v': vid, 'q': '1', 'next': '/panier/'})
        log('panier', r.status)
        shot(p, 'c10_panier', 'Panier', '/panier/')
        shot(p, 'c11_commande', 'Commande : coordonnées et adresse de livraison', '/commande/')
        shot(p, 'c11b_commande_paiement', 'Commande : mode de paiement et code promo', '/commande/', scroll='input[name=pay]')
        try:
            p.fill('input[name=name]', 'Nadine Kabila')
            p.fill('input[name=phone]', '+243 89 555 4411')
            p.select_option('select[name=commune]', 'Lingwala')
            p.fill('[name=addr]', 'Av. Kabinda 21, près de l’école')
            p.locator('input[name=pay][value=livraison]').check()
            p.locator('button.btn.hot.wide').last.click()
            p.wait_for_load_state('domcontentloaded')
            shot(p, 'c12_merci', 'Commande enregistrée')
        except Exception as e:  # noqa: BLE001
            ERRORS.append(f'commande: {e}')
        shot(p, 'c13_suivi', 'Suivre une commande sur téléphone', f'/suivi/?tel={INFO["tel"]}', scroll='.trk-bar, .lmap', wait=4)
        shot(p, 'c15_compte_connexion', 'Compte client : connexion par code', '/compte/')
        m.close()

        m = br.new_context(**MOB, locale='fr-FR')
        m.add_cookies(client_cookie())
        p = m.new_page()
        shot(p, 'c16_compte', 'Compte client : commandes, favoris, adresses', '/compte/')
        m.close()

        # ===== Responsables de boutique =====
        d = br.new_context(**DESK, locale='fr-FR')
        p = d.new_page()
        shot(p, 'b01_creer', 'Créer ma boutique', '/creer/', height=1100)
        shot(p, 'b02_creer_documents', 'Créer ma boutique : documents légaux', '/creer/', scroll='input[type=file]', height=900)
        shot(p, 'b03_connexion', 'Connexion à l’Espace boutique', '/connexion/?espace=boutique')
        login(p, '243815550101')
        shot(p, 'b04_tableau', 'Tableau de bord', '/boutique/', height=1100)
        p.goto(BASE + '/boutique/caisse/')
        settle(p)
        for i in range(2):
            try:
                p.locator('form[data-off-add] button').nth(i * 3).click(timeout=4000)
                settle(p, 0.6)
            except Exception:
                pass
        shot(p, 'b05_caisse', 'Caisse', height=1000)
        shot(p, 'b06_ticket', 'Ticket de caisse', f'/boutique/ticket/{INFO["sale"]}/', height=1100)
        for name, mod, title, h in [
            ('b07_commandes', 'commandes', 'Commandes en ligne et livraisons', 1100),
            ('b08_articles', 'articles', 'Articles et stock', 1100),
            ('b10_cloture', 'cloture', 'Clôture de caisse et dépenses', 1100),
            ('b11_credits', 'credits', 'Ventes à crédit (si BNB les active)', 1000),
            ('b12_retours', 'retours', 'Retours et échanges', 1000),
            ('b13_inventaire', 'inventaire', 'Inventaire', 1000),
            ('b14_promos', 'promos', 'Promotions et codes promo', 1100),
            ('b15_clients', 'clients', 'Clients', 1000),
            ('b16_messages', 'messages', 'Messages clients', 1000),
            ('b17_avis', 'avis', 'Avis clients', 1000),
            ('b18_livreurs', 'livreurs', 'Livreurs', 1000),
            ('b19_equipe', 'equipe', 'Équipe', 1000),
            ('b20_rapports', 'rapports', 'Rapports et exports', 1100),
            ('b21_parametres', 'parametres', 'Paramètres', 1100),
            ('b22_boost', 'boost', 'Partage et boost', 1100),
            ('b23_portefeuille', 'portefeuille', 'Portefeuille', 1100),
            ('b24_forfait', 'forfait', 'Mon forfait', 1100),
            ('b25_documents', 'documents', 'Documents légaux', 1000),
            ('b27_etabs', 'etabs', 'Mes établissements', 1000),
            ('b28_fidelite', 'fidelite', 'Fidélité', 1000),
            ('b29_transferts', 'transferts', 'Transferts de stock', 1000),
        ]:
            shot(p, name, title, f'/boutique/{mod}/', height=h, wait=2 if mod in ('commandes', 'livreurs') else 1.2)
        shot(p, 'b09_article', 'Fiche d’un article : nom, prix, catégorie', '/boutique/articles/p23/', height=1000)
        shot(p, 'b09b_article_photos', 'Fiche d’un article : photos (5 au plus) et variantes', '/boutique/articles/p23/', scroll='h3:has-text("Photos")', height=900)
        shot(p, 'b26_securite', 'Sécurité du compte : double vérification et appareils', '/securite/', height=1100)
        d.close()

        d = br.new_context(**DESK, locale='fr-FR')
        p = d.new_page()
        login(p, '243975550808')
        post_form(p, '/boutique/etablissement/', {'shop': 's12'})
        shot(p, 'b30_factures', 'Factures normalisées (boutique assujettie à la TVA)', '/boutique/factures/', height=1100)
        shot(p, 'b31_sav', 'Garanties et SAV (électro)', '/boutique/sav/', height=1000)
        shot(p, 'b32_devis', 'Devis', '/boutique/devis/', height=1000)
        d.close()

        d = br.new_context(**DESK, locale='fr-FR')
        p = d.new_page()
        login(p, '243975550810')
        shot(p, 'b33_caissier', 'Espace boutique d’un caissier (menu réduit)', '/boutique/caisse/', height=900)
        d.close()

        # ===== Livreurs (navigateur du téléphone) =====
        m = br.new_context(**MOB, locale='fr-FR')
        p = m.new_page()
        shot(p, 'l01_connexion', 'LivBNB : connexion du livreur', '/livbnb/')
        try:
            p.fill('input[name=phone]', INFO['agent_phone'])
            p.fill('input[name=code]', '123456')
            p.locator('.lvform button.lvbtn.pri').last.click()
            p.wait_for_load_state('domcontentloaded')
        except Exception as e:  # noqa: BLE001
            ERRORS.append(f'livbnb login: {e}')
        shot(p, 'l02_en_route', 'LivBNB : en route vers le client', '/livbnb/', wait=4)
        d2 = br.new_context(**DESK, locale='fr-FR')
        p2 = d2.new_page()
        login(p2, '243815550101')
        shot(p2, 'b07b_commande_livraison', 'Commandes en ligne : livraison suivie sur la carte', '/boutique/commandes/', height=1100, wait=4)
        d2.close()
        o.refresh_from_db()
        S.client_confirm(o)
        shot(p, 'l03_valider', 'LivBNB : le client a confirmé, le livreur valide', '/livbnb/', wait=3,
             js="const b=document.getElementById('lvbody'),e=document.querySelector('.lvok');"
                "if(b&&e){b.scrollTop+=e.getBoundingClientRect().top-b.getBoundingClientRect().top-60}")
        shot(p, 'l04_historique', 'LivBNB : historique des livraisons', '/livbnb/?t=hist', wait=2)
        m.close()
        m = br.new_context(**MOB, locale='fr-FR')
        p = m.new_page()
        shot(p, 'c13b_suivi_recue', 'Suivi : réception confirmée, puis avis', f'/suivi/?tel={INFO["tel"]}', scroll='.trk-bar, .lmap', wait=3)
        m.close()

        # ===== Équipe BNB (Console) =====
        d = br.new_context(**DESK, locale='fr-FR')
        p = d.new_page()
        shot(p, 'k00_connexion', 'Connexion à la Console BNB', '/connexion/?espace=console')
        login(p, '243815550900', 'console')
        for name, mod, title, h in [
            ('k01_apercu', '', 'Vue d’ensemble', 1100),
            ('k02_validations', 'validations', 'Validations en trois étapes', 1100),
            ('k04_boutiques', 'boutiques', 'Boutiques', 1100),
            ('k05_commandes', 'commandes', 'Commandes', 1100),
            ('k06_livreurs', 'livreurs', 'Livreurs et livraisons', 1100),
            ('k07_litiges', 'litiges', 'Litiges', 1100),
            ('k08_articles', 'articles', 'Modération des articles', 1100),
            ('k09_finances', 'finances', 'Finances', 1100),
            ('k10_portefeuille', 'portefeuille', 'Paiements pawaPay', 1100),
            ('k11_rapports', 'rapports', 'Rapports et exports', 1100),
            ('k12_abonnements', 'abonnements', 'Abonnements', 1100),
            ('k13_boosts', 'boosts', 'Boosts', 1000),
            ('k14_demos', 'demos', 'Demandes de démo', 1000),
            ('k15_alertes', 'alertes', 'SMS et WhatsApp', 1000),
            ('k16_reglages', 'reglages', 'Forfaits et réglages', 1100),
            ('k17_equipe', 'equipe', 'Équipe BNB', 1000),
            ('k18_journal', 'journal', 'Journal d’audit', 1000),
        ]:
            shot(p, name, title, f'/console/{mod}/' if mod else '/console/', height=h, wait=3 if mod in ('livreurs', '') else 1.2)
        shot(p, 'k03_fiche_boutique', 'Fiche d’une boutique : contrôles et documents chiffrés', '/console/boutiques/s5/', height=1100)
        d.close()

        d = br.new_context(**DESK, locale='fr-FR')
        p = d.new_page()
        login(p, '243825550902', 'console')
        shot(p, 'k19_moderation', 'Console vue par la modération (menu selon le rôle)', '/console/validations/', height=1000)
        d.close()
        br.close()

    INFO['errors'] = ERRORS
    with open(f'{OUT}/captures.json', 'w', encoding='utf-8') as f:
        json.dump(INFO, f, ensure_ascii=False, indent=1, default=str)
    log('terminé', len(INFO.get('captures', {})), 'captures,', len(ERRORS), 'échecs')
    for e in ERRORS:
        log('échec', e)


if __name__ == '__main__':
    main()
