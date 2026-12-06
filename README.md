# Boutique nde Biso (BNB) : version Django

Le marché des boutiques de Kinshasa (mode, quincaillerie, électroménager et électronique) et leur outil de gestion. Cette version est entièrement écrite en **Python avec Django** : le serveur, les pages (gabarits Django) et la base de données. Seuls deux petits fichiers JavaScript restent pour le confort d’affichage : les dessins des articles sans photo et le lien avec l’application Android des livreurs.

| Espace | Adresse | Qui |
|---|---|---|
| Market | `/` | Les clients : catalogue, panier, commande, suivi de la livraison, points de fidélité |
| Créer ma boutique | `/creer/` | Un commerçant qui s’inscrit |
| Espace boutique | `/boutique/` | Propriétaire, gérant, caissier |
| Console BNB | `/console/` | L’équipe BNB : super-admin, finance, modération, support |
| LivBNB Tracker | `/livbnb/` | Les livreurs (navigateur ou application Android `livbnb-android/`) |
| Administration technique | `/django-admin/` | Réservée au technicien (super-utilisateur Django) |

## Installer et essayer sur un PC Windows

1. Installez **Python 3.12** (ou plus récent) depuis python.org, en cochant « Add Python to PATH ».
2. Téléchargez le projet (GitHub : bouton **Code → Download ZIP**) et décompressez-le, par exemple dans `C:\bnb`.
3. Dans l’invite de commandes :

```bat
cd C:\bnb
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py bnb_demo
python manage.py runserver
```

4. Ouvrez `http://127.0.0.1:8000/`.

`bnb_demo` charge des boutiques, articles, commandes et livreurs fictifs. Tous les accès de démonstration ont le mot de passe **Kin2026!demo** ; la commande affiche la liste des identifiants (téléphones). Par exemple : propriétaire `243815550101` (Groupe Elamba), super-admin `243815550900`, finance `243815550901`, modération `243825550902`. Les livreurs se connectent avec leur nom et le code **1234**. Rayon Électro : propriétaire `243975550808` (Électro Kin Gombe et Kin Phone Center), caissière `243975550810`.

**Pour démarrer avec vos vraies données**, ne lancez pas `bnb_demo` : créez le premier super-admin avec `python manage.py bnb_init`, puis les autres membres depuis la Console (Équipe BNB). Les commerçants s’inscrivent eux-mêmes avec « Créer ma boutique ».

**Reprendre les données de l’ancienne version** : dans l’ancienne Console, Forfaits et réglages → Exporter toutes les données (JSON), puis :

```bat
python manage.py bnb_import bnb-export-2026-12-06.json --password MotDePasseProvisoire
```

Les avis, litiges, messages, boosts, devis et fournisseurs sont gardés tels quels (table `bnb_legacydoc`) en attendant leurs écrans dans la version Django.

### Tester avec un téléphone

Le téléphone et le PC doivent être sur le même Wi-Fi.

```bat
python manage.py runserver 0.0.0.0:8000
```

Sur le téléphone, ouvrez `http://ADRESSE-IP-DU-PC:8000/` (commande `ipconfig`, ligne « Adresse IPv4 »). Autorisez Python dans le pare-feu Windows si la page ne s’ouvre pas.

## Ce que fait le serveur (et plus le navigateur)

Tout ce qui touche à l’argent, au stock et aux droits est calculé par Django :

- **Commandes** : le serveur recalcule les prix (prix de gros compris), vérifie et bloque le stock pendant l’enregistrement, choisit le taux de commission du forfait. Un prix envoyé par le navigateur est ignoré.
- **Paiements Vippi** : BNB ne garde aucun argent. Vippi encaisse le paiement Mobile Money, le garde jusqu’à la livraison, verse la part de la boutique et la commission de BNB, exécute les retraits. Le module `bnb/vippi.py` est l’unique point de contact avec Vippi ; il fonctionne en **simulation** tant que le branchement réel n’est pas fait. Les notifications de Vippi arrivent sur `/api/vippi/notification/` et sont vérifiées par leur signature HMAC-SHA256 (`BNB_VIPPI_SECRET`).
- **Livraisons LivBNB** : à la commande payée (ou confirmée), le serveur propose la mission au livreur en ligne le plus proche du client ; sans réponse en 3 minutes, elle passe au suivant. Le client confirme la réception, le livreur valide : la livraison est réglée (versement, commission, points de fidélité).
- **Validation des boutiques en trois étapes** par trois personnes différentes : modération (documents et contenu), finance (forfait, compte Vippi, Mobile Money), super-admin (activation). Chaque rôle ne signe que son étape.
- **Transferts de stock** entre établissements d’un même compte (dépôt ↔ boutiques), avec réception et écarts.
- **Fidélité** : points gagnés en caisse et sur le Market, réduction en caisse.
- **Journal d’audit** de chaque décision de l’équipe BNB.

## Électroménager et électronique

Le type d’établissement « Électroménager et électronique » ouvre le rayon **Électro** du Market (gros et petit électroménager, TV et audio, téléphones et tablettes, informatique, énergie et solaire, accessoires) et ajoute à l’Espace boutique :

- **Fiche appareil** : marque, modèle, état (neuf, reconditionné, occasion), garantie en mois, caractéristiques (« Capacité : 300 L »), versions (128 Go, 300 L…). Le Market filtre par marque et par état.
- **Numéro de série ou IMEI** : pour un appareil suivi, la caisse refuse la vente sans numéro, et refuse un numéro déjà vendu dans le compte. Pour une commande en ligne, la boutique note les numéros avant de remettre l’appareil.
- **Garanties** : ouvertes automatiquement à la vente en caisse ou à la livraison de la commande, imprimées sur le ticket et visibles par le client dans « Suivre une commande ».
- **Module Garanties et SAV** : retrouver un appareil par son numéro ou le téléphone du client, enregistrer le dépôt (sous garantie sans frais, ou hors garantie sur devis), puis suivre : en réparation, prêt à rendre, rendu, échangé contre un neuf (le nouvel appareil reprend la garantie) ou refusé.
- **Articles encombrants** (frigo, machine à laver, climatiseur, groupe électrogène, panneaux solaires) : la mission LivBNB n’est proposée qu’aux livreurs en voiture.

## Sécurité en place

- Mots de passe hachés (PBKDF2), longueur minimale 8, mots de passe trop courants refusés.
- Blocage temporaire après 6 essais de connexion ratés (Espace boutique, Console, LivBNB).
- Protection CSRF sur tous les formulaires, cookies `HttpOnly`, protection contre l’affichage dans un cadre (clickjacking), échappement automatique des gabarits (XSS), requêtes SQL paramétrées par l’ORM.
- Rôles vérifiés à chaque page : un commerçant ne voit que les établissements de son compte, un caissier que la caisse, les commandes et les articles ; chaque module de la Console a ses rôles.
- Le client ne voit le suivi que des commandes passées avec son numéro.
- La position GPS des livreurs est envoyée avec un jeton signé, valable 7 jours.
- En production (`BNB_HTTPS=1`) : redirection HTTPS, cookies sécurisés, HSTS.

## Base de données

Par défaut : **SQLite** (un fichier `bnb.sqlite3`, rien à installer). Pour MySQL 8 (ou MariaDB 10.5+) ou PostgreSQL, copiez `.env.exemple` en `.env` et réglez `BNB_DB`, `BNB_DB_NAME`, `BNB_DB_USER`, `BNB_DB_PASSWORD`, `BNB_DB_HOST`. Installez le pilote : `pip install PyMySQL` (MySQL) ou `pip install "psycopg[binary]"` (PostgreSQL). Puis `python manage.py migrate`.

La version de MariaDB livrée avec XAMPP 8.2 (10.4) est trop ancienne pour Django 5 : utilisez SQLite pour les essais, ou MySQL 8.

Sauvegarde : copiez `bnb.sqlite3` et le dossier `media/` (photos des articles). Avec MySQL : `mysqldump`.

## Mettre en ligne

1. Un serveur virtuel (VPS) Linux ou un hébergeur Python, un nom de domaine et un certificat HTTPS (Let’s Encrypt).
2. `.env` : `BNB_DEBUG=0`, `BNB_SECRET_KEY` (longue phrase secrète), `BNB_ALLOWED_HOSTS=bnb.example.cd`, `BNB_HTTPS=1`, `BNB_CSRF_ORIGINS=https://bnb.example.cd`, base MySQL ou PostgreSQL.
3. `pip install -r requirements.txt gunicorn`, `python manage.py migrate`, `python manage.py collectstatic`, puis `gunicorn bnb_site.wsgi` derrière nginx (Windows : `waitress-serve bnb_site.wsgi:application`).
4. Les fichiers statiques sont servis par Django (whitenoise) ; les photos par Django aussi (`BNB_SERVE_MEDIA=1`, par défaut) ou par nginx.

## Cartes

Les livraisons se suivent sur une vraie carte (OpenStreetMap, bibliothèque Leaflet 1.9.4 livrée dans `bnb/static/bnb/vendor/leaflet/`) :

- **client** (« Suivre une commande ») : la boutique, son adresse et le livreur qui avance, avec l’itinéraire par la route ;
- **livreur** (LivBNB) : la mission sur la carte, et les boutons « Itinéraire vers la boutique » et « Itinéraire vers le client » qui ouvrent Google Maps (navigation guidée dans l’application Android) ;
- **boutique** : chaque livraison en cours dans Commandes en ligne (mise à jour toutes les 6 secondes) et la carte de ses livreurs dans Livreurs (toutes les 8 secondes) ;
- **Console** : tous les livreurs et toutes les livraisons en cours.

Chaque boutique place son entrée sur la carte dans **Paramètres** (« Je suis à la boutique : utiliser ma position », ou en déplaçant le repère) ; sa vitrine affiche alors « Où nous trouver ». À la commande, le client peut partager sa position exacte. Sans position, BNB utilise le centre de la commune. Sans connexion Internet, le plan schématique de Kinshasa reste affiché.

Réglages (`.env`) : `BNB_MAP_TILES` (fond de carte, OpenStreetMap par défaut), `BNB_MAP_ATTR` (mention des sources), `BNB_MAP_ROUTER` (itinéraires OSRM ; vide pour des lignes droites). Les serveurs publics d’OpenStreetMap et d’OSRM conviennent aux essais et à un petit trafic ; avec beaucoup de clients, prenez un fournisseur de tuiles avec clé (MapTiler, Stadia, Mapbox…) et votre propre serveur OSRM. La position GPS du navigateur (« utiliser ma position ») ne fonctionne qu’en HTTPS, ou sur `127.0.0.1` pendant les essais.

## Application Android des livreurs

Le dossier `livbnb-android/` contient l’application LivBNB 2.1 en Kotlin : l’écran `/livbnb/` en plein écran, le GPS réel du téléphone (envoyé à `/api/livbnb/position/`, même à l’arrêt), les nouvelles missions notifiées même écran éteint, la navigation guidée Google Maps, l’écran allumé pendant une livraison et l’exemption d’économie de batterie. GitHub construit l’APK à chaque modification (onglet **Actions**, workflow **LivBNB Android**). Déposez le fichier sur le serveur dans `media/telechargements/livbnb.apk` : l’écran de connexion de LivBNB propose alors son téléchargement. Détails : `livbnb-android/README.md`.

## Tests automatiques

```bat
python manage.py test bnb
```

Sur GitHub, le workflow **BNB Django** lance à chaque envoi les contrôles de Django, charge les données de démonstration et passe les tests (pages, commande, caisse, transferts, validation en trois étapes, livraison LivBNB, rayon Électro, garanties et SAV, API, sécurité). Il génère aussi les migrations de la base quand les modèles changent.

## Organisation du code

| Dossier ou fichier | Rôle |
|---|---|
| `bnb_site/settings.py` | Réglages (variables `BNB_…`, base, sécurité) |
| `bnb/models.py` | Tables : comptes, boutiques, articles, commandes, caisse, portefeuille, transferts, fidélité, livreurs, journal |
| `bnb/services.py` | Règles métier : commandes, livraisons, caisse, fidélité, transferts, validation, abonnements |
| `bnb/vippi.py` | Branchement à l’agrégateur Vippi (simulation par défaut) |
| `bnb/geo.py` | Positions, trajets et carte schématique de Kinshasa |
| `bnb/views/` | Pages : `market.py`, `shop.py` (Espace boutique), `console.py`, `livbnb.py` (livreurs et API) |
| `bnb/templates/bnb/` | Gabarits HTML des pages |
| `bnb/static/bnb/` | Feuille de style, icônes, petits scripts d’affichage |
| `bnb/management/commands/` | `bnb_demo`, `bnb_import`, `bnb_init` |
| `bnb/tests/` | Tests automatiques |

## Écrans encore à reprendre de l’ancienne version

La version Django couvre les parcours principaux. Ces écrans de l’ancienne version arrivent dans les prochaines étapes (leurs données importées sont conservées) : devis et réapprovisionnement des quincailleries (fournisseurs, bons de commande), commandes sur mesure des ateliers, rapports détaillés, messages et avis des clients, litiges et remboursements, modération des articles signalés, partage et boosts, abonnements et demandes de démo dans la Console, graphiques des finances.
