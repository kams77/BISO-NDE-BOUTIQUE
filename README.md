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

Les avis, litiges, messages, boosts, devis et fournisseurs de l’ancienne version sont repris dans leurs écrans.

Les articles de démonstration ont de vraies photos, sous licence libre (Wikimedia Commons) : l’auteur et la licence sont écrits sous chaque photo (en texte, sans lien vers un autre site), et une douzaine d’articles ont une galerie de 2 ou 3 photos. `bnb_demo --sans-photos` garde les dessins. Si la démo est déjà chargée sans photos : `python manage.py bnb_photos_demo` les ajoute sans rien effacer.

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
- Le client ne voit le suivi que des commandes passées avec son numéro ; dès qu’un fournisseur SMS ou WhatsApp est branché, il doit aussi saisir le code reçu sur ce numéro.
- Politique de contenu (CSP) stricte : aucun script venu d’ailleurs ne peut s’exécuter dans les pages ; permissions du navigateur limitées.
- Photos vérifiées par le serveur : un fichier qui n’est pas une vraie image est refusé ; chaque photo est réenregistrée en JPEG, sans ses métadonnées (position GPS du téléphone).
- Photos des articles : facultatives, 5 au plus par article. La première (« Photo principale ») s’affiche dans les listes du Market, les autres dans la galerie de la fiche ; « Mettre en premier » change la photo principale. Sans photo, l’article garde son dessin.
- Aucun lien vers un autre site dans les pages : crédits des photos en texte, itinéraires par l’application de cartes du téléphone (lien `geo:`), WhatsApp par l’application (`whatsapp://`), partage par le menu « Partager » du téléphone.
- Formulaires publics (questions, avis, réclamations, signalements, démos) limités par adresse, contre les envois en masse.
- Documents légaux des établissements (RCCM, Id. Nat., NIF, pièce d’identité, patente…) chiffrés en AES-256-GCM dès l’envoi, dans un dossier privé que le site ne sert jamais. Seule l’équipe de validation (super-admin, modération, finance) peut les ouvrir ; chaque ouverture est inscrite au journal d’audit ; la boutique elle-même ne peut plus les télécharger. Le vrai format de chaque fichier est vérifié (PDF, JPG, PNG, WEBP, HEIC, Word, ODT ; 10 Mo au plus) et un même fichier envoyé par deux comptes est signalé.
- La position GPS des livreurs est envoyée avec un jeton signé, valable 7 jours.
- En production (`BNB_HTTPS=1`) : redirection HTTPS, cookies sécurisés, HSTS.

## Base de données

Par défaut : **SQLite** (un fichier `bnb.sqlite3`, rien à installer). Pour MySQL 8 (ou MariaDB 10.5+) ou PostgreSQL, copiez `.env.exemple` en `.env` et réglez `BNB_DB`, `BNB_DB_NAME`, `BNB_DB_USER`, `BNB_DB_PASSWORD`, `BNB_DB_HOST`. Installez le pilote : `pip install PyMySQL` (MySQL) ou `pip install "psycopg[binary]"` (PostgreSQL). Puis `python manage.py migrate`.

La version de MariaDB livrée avec XAMPP 8.2 (10.4) est trop ancienne pour Django 5 : utilisez SQLite pour les essais, ou MySQL 8.

Sauvegarde : `python manage.py bnb_backup` (base, photos et documents chiffrés dans un zip). À la main : copiez `bnb.sqlite3`, le dossier `media/` (photos) et le dossier `prive/` (documents chiffrés). Avec MySQL : `mysqldump`.

## Mettre en ligne

Le guide pas à pas est dans **`DEPLOIEMENT.md`** : un serveur Linux, Docker, et `docker compose up -d` démarre la base PostgreSQL, BNB, le HTTPS automatique (Caddy) et une sauvegarde chaque jour (`python manage.py bnb_backup`, restauration avec `bnb_restore`). Après une mise à jour qui touche aux photos : `python manage.py bnb_photos` crée les vignettes des photos déjà en ligne.

Sans Docker : `pip install -r requirements.txt gunicorn`, `BNB_STATIC_MANIFEST=1`, `python manage.py migrate`, `python manage.py collectstatic`, puis `gunicorn bnb_site.wsgi` derrière nginx (Windows : `waitress-serve bnb_site.wsgi:application`).

## Vitesse sur une petite connexion

- Photos réduites à 1 600 px et vignettes de 480 px dans les listes (une page de catalogue pèse quelques centaines de Ko au lieu de plusieurs Mo).
- Fichiers CSS et JavaScript compressés et gardés en cache un an par les téléphones (noms avec empreinte), pages compressées par Caddy.
- La bibliothèque de cartes ne se charge que sur les pages qui ont une carte.
- Index de base de données sur les recherches fréquentes (commandes par boutique et par état, articles publiés, portefeuille).

## Cartes

Les livraisons se suivent sur une vraie carte (OpenStreetMap, bibliothèque Leaflet 1.9.4 livrée dans `bnb/static/bnb/vendor/leaflet/`) :

- **client** (« Suivre une commande ») : la boutique, son adresse et le livreur qui avance, avec l’itinéraire par la route ;
- **livreur** (LivBNB) : la mission sur la carte, et les boutons « Itinéraire vers la boutique » et « Itinéraire vers le client » qui ouvrent l’application de cartes du téléphone (navigation guidée Google Maps dans l’application Android) ;
- **boutique** : chaque livraison en cours dans Commandes en ligne (mise à jour toutes les 6 secondes) et la carte de ses livreurs dans Livreurs (toutes les 8 secondes) ;
- **Console** : tous les livreurs et toutes les livraisons en cours.

Chaque boutique place son entrée sur la carte dans **Paramètres** (« Je suis à la boutique : utiliser ma position », ou en déplaçant le repère) ; sa vitrine affiche alors « Où nous trouver ». À la commande, le client peut partager sa position exacte. Sans position, BNB utilise le centre de la commune. Sans connexion Internet, le plan schématique de Kinshasa reste affiché.

Réglages (`.env`) : `BNB_MAP_TILES` (fond de carte, OpenStreetMap par défaut), `BNB_MAP_ATTR` (mention des sources), `BNB_MAP_ROUTER` (itinéraires OSRM ; vide pour des lignes droites). Les serveurs publics d’OpenStreetMap et d’OSRM conviennent aux essais et à un petit trafic ; avec beaucoup de clients, prenez un fournisseur de tuiles avec clé (MapTiler, Stadia, Mapbox…) et votre propre serveur OSRM. La position GPS du navigateur (« utiliser ma position ») ne fonctionne qu’en HTTPS, ou sur `127.0.0.1` pendant les essais.

## Application Android des livreurs

Le dossier `livbnb-android/` contient l’application LivBNB 3.0 en Kotlin (version finale, signée) : l’écran `/livbnb/` en plein écran, le GPS réel du téléphone (envoyé à `/api/livbnb/position/`, même à l’arrêt), les nouvelles missions notifiées même écran éteint, la navigation guidée, l’écran allumé pendant une livraison, l’exemption d’économie de batterie et la mise à jour depuis le serveur. GitHub construit l’APK à chaque modification (onglet **Actions**, workflow **LivBNB Android**) et l’essaie sur deux émulateurs (workflow **LivBNB essai Android**). Déposez-le sur le serveur avec `python manage.py bnb_livbnb_apk livbnb.apk` : l’écran de connexion de LivBNB propose son téléchargement, et les téléphones qui ont déjà l’application reçoivent la mise à jour. Détails, signature et installation : `livbnb-android/README.md`.

## Tests automatiques

```bat
python manage.py test bnb
```

Sur GitHub, le workflow **BNB Django** lance à chaque envoi les contrôles de Django, charge les données de démonstration et passe les tests (pages, commande, caisse, transferts, validation en trois étapes, livraison LivBNB, rayon Électro, garanties et SAV, rapports et exports, documents chiffrés, API, sécurité). Il génère aussi les migrations de la base quand les modèles changent.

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
| `bnb/reports.py`, `bnb/exports.py` | Rapports (calculs) et exports Excel, PDF, CSV, ZIP |
| `bnb/vault.py`, `bnb/documents.py` | Chiffrement et vérification des documents légaux |
| `bnb/management/commands/` | `bnb_demo`, `bnb_import`, `bnb_init`, `bnb_backup`, `bnb_restore`, `bnb_photos`, `bnb_photos_demo`, `bnb_resumes`, `bnb_cle_documents`, `bnb_livbnb_apk` |
| `bnb/tests/` | Tests automatiques |

## Tous les écrans

**Espace boutique** : tableau de bord, commandes en ligne (avec réclamations), caisse (aussi sans connexion), clôture de caisse et dépenses, ventes à crédit (si BNB les active), retours et échanges, devis (quincaillerie et électro, convertis en vente), clients, articles et stock, transferts, inventaire, promotions et codes promo, stock et fournisseurs (bons de commande, valeur du stock), prix de gros, sur mesure (ateliers), fidélité, garanties et SAV (électro), messages clients, avis clients, établissements, portefeuille Vippi, partage et boost, livreurs, équipe, rapports et exports, factures normalisées, documents légaux, forfait, paramètres, sécurité du compte (double vérification, appareils connectés).

**Market** : compte client (connexion par code SMS ou WhatsApp, commandes, adresses, favoris, fidélité, garanties, avoirs, mes données), prix en promotion et codes promo, rayons Mode, Quincaillerie et Électro, rubrique Sponsorisé, fiche article avec avis vérifiés, question à la boutique et signalement, vitrine des boutiques avec note, panier, commande, suivi (livreur sur la carte, avis, réclamation, réponses des boutiques), demande de démo (« Vendre sur BNB »).

**Console** : vue d’ensemble, finances, rapports et exports, boutiques, validations en trois étapes (documents chiffrés à vérifier), abonnements, demandes de démo, commandes, livreurs et livraisons, boosts, litiges (remboursement Vippi, récupération sur les versements), modération des articles, portefeuille BNB · Vippi, SMS et WhatsApp, forfaits et réglages, équipe, journal d’audit.

## Gestion de la boutique

- **Clôture de caisse** : ouverture avec le fond de caisse, dépenses (transport, électricité, carburant du groupe…), comptage le soir. BNB calcule l’argent attendu dans le tiroir ; un écart doit être expliqué et, à partir de 5 $, le propriétaire reçoit un SMS. Rapport de la journée imprimable (Z).
- **Ventes à crédit et acomptes** : **désactivées par défaut**. Seul le super-admin les active (Console, Forfaits et réglages : pour toutes les boutiques, ou pour les boutiques choisies depuis leur fiche). Ensuite : paiement « Crédit » en caisse avec un acompte, plafond par client sur tout le compte, échéance, rappels par SMS, remboursements notés dans la caisse du jour.
- **Retours et échanges** : depuis le n° du ticket ou de la commande ; remboursement, avoir (bon d’achat valable dans tous les établissements, code envoyé par SMS) ou échange immédiat ; remise en stock ; un appareil repris libère son numéro de série.
- **Inventaire** : comptage physique (tout le stock ou une catégorie), écarts corrigés à la validation sans perdre les ventes faites pendant le comptage ; corrections motivées (casse, vol, perte, périmé…) avec leur valeur.
- **Promotions** : réductions automatiques (pourcentage, montant, lot « 3 achetés, 1 offert »), sur tout le magasin, des catégories ou des articles, au Market et/ou en caisse ; codes promo avec achat minimum et nombre d’utilisations.
- **Factures normalisées** (boutiques assujetties à la TVA) : chaque vente en caisse et chaque commande livrée a sa facture (HT, TVA 16 %, TTC). Mode e-DEF : la boutique normalise la facture sur la plateforme de la DGI puis recopie ses références (n°, code DEF, code de sécurité, QR code) ; la facture imprimée les porte. Mode connecteur : envoi automatique à un DEF ou SFE homologué (`BNB_DEF_API_URL`, à adapter au format fourni par la DGI dans `bnb/fiscal.py`).
- **Caisse sans connexion** : si Internet coupe, la caisse continue sur l’appareil ; les ventes sont envoyées au serveur au retour du réseau, sans doublon, avec les prix et le stock recalculés. La page de caisse gardée sur l’appareil est effacée à la déconnexion.

## Comptes clients et sécurité des accès

- **Compte client** : le client se connecte avec son numéro et un code reçu par SMS ou WhatsApp, sans mot de passe. Tout ce qui est déjà lié à son numéro apparaît (commandes, garanties, points de fidélité, avoirs, crédits). Il garde ses adresses et ses favoris, choisit de recevoir ou non les offres, télécharge ses données et peut supprimer son compte. Acheter sans compte reste possible. Sans fournisseur de SMS, les comptes ne s’ouvrent pas en production ; sur un PC d’essai (`BNB_DEBUG=1`), le code s’affiche à l’écran.
- **Double vérification** (Espace boutique et Console, page « Sécurité du compte ») : application d’authentification (Google Authenticator, Microsoft Authenticator…), 8 codes de secours. Le super-admin peut la rendre obligatoire pour toute l’équipe BNB.
- **Appareils connectés** : liste des appareils, déconnexion à distance, SMS d’alerte à la connexion depuis un nouvel appareil.
- **Vos données personnelles** : page publique `/confidentialite/` (données gardées, usages, protections, droits).

## Rapports et export des données

**Espace boutique, Rapports** (forfaits Pro et Entreprise) : ventes, articles vendus avec la marge, stock, commandes en ligne, clients, portefeuille Vippi et ventes par vendeur. Période au choix (7 jours, 30 jours, ce mois, mois dernier, 90 jours, année, dates choisies), pour un établissement ou tout le compte, avec un graphique. Chaque rapport s’exporte en **Excel** (avec filtres et sous-totaux), en **PDF** mis en page ou en **CSV**. Le propriétaire peut aussi recevoir un résumé des ventes par SMS ou WhatsApp, chaque matin ou chaque lundi.

**Export complet des données** : le propriétaire télécharge tout l’historique du compte (articles, ventes, commandes, clients, portefeuille, fournisseurs, devis, garanties, fidélité, avis, équipe) en classeur Excel ou en fichiers CSV, quel que soit son forfait (aussi depuis Paramètres). Chaque export est inscrit au journal.

**Console, Rapports et exports** (super-admin, finance) : activité, revenus de BNB par boutique, boutiques, livraisons LivBNB, communes, litiges ; export des données de la plateforme (le journal d’audit et les comptes pour le super-admin seulement).

Les résumés partent avec `python manage.py bnb_resumes`, à lancer toutes les heures (le service `taches` de docker-compose le fait ; sous Windows, le Planificateur de tâches).

## Documents légaux des boutiques

À l’inscription (« Créer ma boutique ») ou plus tard dans **Documents légaux**, la boutique joint sa pièce d’identité, son RCCM, son Id. Nat., son NIF et, si elle les a, sa patente, son bail et une photo de la devanture. La modération ouvre chaque document, le déclare **conforme** ou **à refaire** (le motif part à la boutique par SMS) ; l’étape « Modération » ne peut pas être validée sans les quatre documents exigés et conformes.

Les fichiers sont chiffrés avec la clé `BNB_DOCS_KEY` (créée par `python manage.py bnb_cle_documents`). Sans elle, la clé est dérivée de `BNB_SECRET_KEY` : acceptable sur un PC d’essai, pas en production. **Gardez une copie de la clé hors du serveur** : sans elle, les documents sont illisibles, même depuis une sauvegarde.

## Alertes SMS et WhatsApp

BNB prévient chacun au bon moment : la boutique d’une nouvelle commande, d’une question ou d’une réclamation ; le client de la confirmation, du livreur en route, de la livraison, des réponses et des décisions du support ; le livreur sans l’application d’une nouvelle mission ; le client SAV quand son appareil est prêt. Fournisseurs : Africa’s Talking ou Twilio pour les SMS, WhatsApp Cloud API (Meta) ou Twilio pour WhatsApp. Sans réglage, les messages sont simulés et visibles dans la Console. Réglages : `DEPLOIEMENT.md`, section 7.
