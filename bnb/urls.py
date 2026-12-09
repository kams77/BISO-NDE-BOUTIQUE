from django.urls import path
from django.views.i18n import set_language

from .views import compte, console, docs, gestion, livbnb, market, paiement, securite, shop

app_name = 'bnb'

urlpatterns = [
    # Market (public)
    path('', market.home, name='market'),
    path('articles/', market.catalogue, name='catalogue'),
    path('a/<str:pid>/', market.product, name='product'),
    path('a/<str:pid>/question/', market.product_ask, name='product_ask'),
    path('a/<str:pid>/signaler/', market.product_report, name='product_report'),
    path('b/<str:sid>/', market.vitrine, name='vitrine'),
    path('panier/', market.cart, name='cart'),
    path('commande/', market.checkout, name='checkout'),
    path('commande/frais/', market.checkout_fees, name='checkout_fees'),
    path('commande/merci/', market.thanks, name='thanks'),
    path('suivi/', market.track, name='track'),
    path('suivi/<str:oid>/livraison/', market.track_fragment, name='track_fragment'),
    path('suivi/<str:oid>/recu/', market.track_received, name='track_received'),
    path('suivi/<str:oid>/livreur/', market.track_rate, name='track_rate'),
    path('suivi/<str:oid>/code/', market.track_code, name='track_code'),
    path('suivi/<str:oid>/avis/', market.track_review, name='track_review'),
    path('suivi/<str:oid>/reclamation/', market.track_dispute, name='track_dispute'),
    path('demo/', market.demo, name='demo'),
    path('confidentialite/', market.privacy, name='confidentialite'),
    path('conditions/vente/', market.cgv, name='cgv'),
    path('conditions/vendeurs/', market.cgu, name='cgu'),
    path('creer/', market.register, name='register'),
    path('inscription/code/', market.register_code, name='register_code'),
    path('connexion/', market.login_view, name='login'),
    path('connexion/code/', securite.login_code, name='login_code'),
    path('securite/', securite.page, name='securite'),
    # Comptes clients
    path('compte/', compte.home, name='compte'),
    path('compte/code/', compte.code, name='compte_code'),
    path('compte/deconnexion/', compte.sign_out, name='compte_logout'),
    path('compte/donnees/', compte.donnees, name='compte_donnees'),
    path('compte/favori/<str:pid>/', compte.favori, name='compte_favori'),
    path('deconnexion/', market.logout_view, name='logout'),
    path('mot-de-passe/', market.password_view, name='password'),
    path('livbnb.webmanifest', market.manifest, name='manifest'),
    path('sw.js', market.service_worker, name='sw'),
    # Espace boutique
    path('boutique/', shop.home, name='shop'),
    path('boutique/etablissement/', shop.switch, name='shop_switch'),
    path('boutique/articles/nouveau/', shop.article_edit, name='shop_article_new'),
    path('boutique/articles/<str:pid>/', shop.article_edit, name='shop_article'),
    path('boutique/ticket/<str:sid>/', shop.receipt, name='shop_receipt'),
    path('boutique/commandes/<str:oid>/livraison/', shop.shop_liv, name='shop_liv'),
    path('boutique/caisse/sync/', gestion.caisse_sync, name='caisse_sync'),
    path('boutique/<str:module>/', shop.module, name='shop_module'),
    # Console BNB
    path('console/', console.home, name='console'),
    path('console/boutiques/<str:sid>/', console.fiche, name='console_fiche'),
    path('console/documents/<str:did>/', docs.console_document, name='console_doc'),
    path('console/<str:module>/', console.module, name='console_module'),
    # LivBNB
    path('livbnb/', livbnb.page, name='livbnb'),
    path('livbnb/etat/', livbnb.state, name='livbnb_state'),
    path('api/ping/', livbnb.ping, name='api_ping'),
    path('api/livbnb/position/', livbnb.position, name='api_position'),
    path('api/itineraire/', livbnb.itineraire, name='api_route'),
    path('api/sante/', livbnb.sante, name='api_health'),
    path('langue/', set_language, name='set_language'),
    path('api/pawapay/<str:kind>/', paiement.callback, name='api_pawapay'),
    path('paiement/<str:pid>/etat/', paiement.status, name='payment_status'),
]
