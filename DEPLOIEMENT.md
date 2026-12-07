# Mettre BNB en ligne

Ce guide met Boutique nde Biso sur Internet avec une adresse en HTTPS (`https://bnb.example.cd`), une base PostgreSQL et une sauvegarde automatique chaque jour. Comptez une heure la première fois.

## 1. Ce qu’il faut

- **Un serveur virtuel (VPS)** Linux Ubuntu 24.04 : 2 Go de mémoire et 40 Go de disque suffisent pour commencer (Hetzner, Contabo, OVHcloud, DigitalOcean : de 5 à 12 $ par mois).
- **Un nom de domaine** (par exemple `bnb.cd` ou `bnb.example.cd`).
- Chez le gestionnaire du domaine, un enregistrement **A** qui pointe le domaine vers l’adresse IP du serveur (et `www` si vous le voulez). Attendez qu’il soit actif : `ping bnb.example.cd` doit répondre avec l’IP du serveur.

## 2. Installer Docker sur le serveur

Connectez-vous au serveur (`ssh root@ADRESSE-IP`), puis :

```sh
curl -fsSL https://get.docker.com | sh
apt install -y git
```

## 3. Récupérer BNB et le régler

```sh
git clone https://github.com/kams77/BISO-NDE-BOUTIQUE.git bnb
cd bnb
cp .env.exemple .env
nano .env
```

Dans `.env`, réglez au minimum :

```
BNB_DEBUG=0
BNB_DOMAIN=bnb.example.cd
BNB_SECRET_KEY=une-longue-phrase-secrete-que-personne-ne-connait
BNB_HTTPS=1
BNB_DB_PASSWORD=un-mot-de-passe-solide-pour-la-base
BNB_DOCS_KEY=cle-de-chiffrement-des-documents
```

Pour une clé secrète au hasard : `python3 -c "import secrets; print(secrets.token_urlsafe(50))"`. Pour la clé des documents légaux des boutiques : `python3 -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip('='))"` (ou, une fois BNB démarré, `docker compose exec web python manage.py bnb_cle_documents`). **Notez ces deux clés dans un endroit sûr hors du serveur** : sans `BNB_DOCS_KEY`, les documents chiffrés ne peuvent plus être ouverts.

Le dépôt GitHub est privé : `git clone` demande votre nom d’utilisateur GitHub et un jeton d’accès personnel (GitHub → Settings → Developer settings → Personal access tokens), à créer pour ce serveur seulement.

## 4. Démarrer

```sh
docker compose up -d --build
docker compose exec web python manage.py bnb_init
```

`bnb_init` crée le premier super-admin (nom, téléphone, mot de passe). Ouvrez `https://bnb.example.cd` : le certificat HTTPS est obtenu tout seul en une minute. La Console est sur `/console/`.

Cinq services tournent :

| Service | Rôle |
|---|---|
| `db` | Base PostgreSQL (données dans le volume `db`) |
| `web` | BNB (Django et gunicorn), met la base à jour à chaque démarrage |
| `caddy` | HTTPS, compression, photos des articles |
| `backup` | Sauvegarde quotidienne de la base, des photos et des documents chiffrés |
| `taches` | Résumés des ventes par SMS ou WhatsApp, vérifiés toutes les heures |

Pour essayer avec les données de démonstration (pas sur le vrai site) : `docker compose exec web python manage.py bnb_demo`.

## 5. Sauvegardes

Chaque jour, `backup` crée `bnb-AAAA-MM-JJ_HHMM.zip` (base, photos et documents des boutiques, toujours chiffrés) et garde les 14 dernières (`BNB_BACKUP_KEEP`). La clé `BNB_DOCS_KEY` n’est jamais dans la sauvegarde : gardez-la à part. Pour en faire une tout de suite et la copier sur votre PC :

```sh
docker compose exec web python manage.py bnb_backup
docker compose cp web:/app/backups ./sauvegardes
scp -r root@ADRESSE-IP:bnb/sauvegardes .        # depuis votre PC
```

Gardez toujours une copie hors du serveur (PC, Google Drive…). Pour restaurer dans une base neuve :

```sh
docker compose cp bnb-2026-12-07_0300.zip web:/app/backups/
docker compose exec web python manage.py bnb_restore /app/backups/bnb-2026-12-07_0300.zip
```

## 6. Mettre à jour BNB

```sh
cd bnb
git pull
docker compose up -d --build
```

La base est mise à jour automatiquement. Faites une sauvegarde juste avant.

Changer la clé des documents : mettez `BNB_DOCS_KEY=nouvelle_cle,ancienne_cle` dans `.env`, `docker compose up -d`, puis `docker compose exec web python manage.py bnb_cle_documents --rechiffrer` ; ensuite seulement, retirez l’ancienne clé.

## 7. Brancher les SMS et WhatsApp

Sans réglage, les alertes sont simulées : elles apparaissent dans la Console (**SMS et WhatsApp**) sans être envoyées.

- **SMS avec Africa’s Talking** (fonctionne en RDC) : créez un compte, demandez un nom d’expéditeur (« BNB »), puis dans `.env` : `BNB_SMS_PROVIDER=africastalking`, `BNB_AT_USERNAME`, `BNB_AT_API_KEY`, `BNB_AT_SENDER=BNB`.
- **SMS avec Twilio** : `BNB_SMS_PROVIDER=twilio`, `BNB_TWILIO_SID`, `BNB_TWILIO_TOKEN`, `BNB_TWILIO_FROM` (numéro Twilio).
- **WhatsApp (Meta, WhatsApp Cloud API)** : créez une application sur developers.facebook.com, ajoutez WhatsApp, notez le jeton et l’identifiant du numéro. Meta impose un **modèle de message** approuvé pour écrire en premier à un client : créez le modèle `bnb_alerte` (catégorie « Utilitaire », langue français, un seul paramètre `{{1}}`). Puis : `BNB_WHATSAPP_PROVIDER=meta`, `BNB_WA_TOKEN`, `BNB_WA_PHONE_ID`, `BNB_WA_TEMPLATE=bnb_alerte`.

Avec WhatsApp et SMS branchés, BNB essaie WhatsApp d’abord, puis le SMS si WhatsApp échoue (`BNB_NOTIFY_FIRST=sms` pour l’inverse). Après chaque changement de `.env` : `docker compose up -d`. Envoyez-vous un message de test depuis la Console.

## 8. Après la mise en ligne

- **Application LivBNB** : au premier lancement, chaque livreur saisit `https://bnb.example.cd/`.
- **Vippi** : tant que `BNB_VIPPI_MODE=simulation`, aucun argent réel ne circule. Le branchement réel se fait dans `bnb/vippi.py` avec les accès fournis par Vippi.
- **Cartes** : les serveurs publics OpenStreetMap et OSRM conviennent au démarrage. Avec beaucoup de trafic, prenez un fournisseur de cartes avec clé (`BNB_MAP_TILES`).
- **Journal du serveur** : `docker compose logs -f web`.
- **Sécurité** : gardez le serveur à jour (`apt update && apt upgrade`), n’ouvrez que les ports 22, 80 et 443, et ne partagez jamais le fichier `.env`.
