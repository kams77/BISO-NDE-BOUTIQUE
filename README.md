# Boutique nde Biso : version locale (PHP + MySQL)

Cette version tourne sur votre ordinateur, avec vos vraies données enregistrées dans une base MySQL ou MariaDB. Elle contient le Market, l’Espace boutique, la Console BNB et l’application des livreurs LivBNB Tracker (aperçu web), comme la version en ligne.

## Contenu du dossier

| Élément | Rôle |
|---|---|
| `index.html` | L’application (Market, Espace boutique, Console, LivBNB Tracker) |
| `bnb-local.js` | Relie l’application à l’API locale et met l’écran à jour en direct (toutes les 1,5 s) |
| `api/index.php` | API : lecture, enregistrement, connexions, droits d’écriture |
| `api/lib.php` | Accès à MySQL et définition des tables |
| `install/index.php` | Installation guidée (tables, données de départ, premiers accès) |
| `install/schema.sql` | Schéma MySQL complet, pour information ou création manuelle |
| `install/demo.json` | Données de démonstration (facultatives) |
| `uploads/` | Photos des articles envoyées par les boutiques (un dossier par établissement) |

## Prérequis

- PHP 8.0 ou plus récent, avec l’extension `pdo_mysql` (activée par défaut dans XAMPP, WAMP et Laragon).
- MySQL 5.7 ou plus récent, ou MariaDB 10.3 ou plus récent.
- Un navigateur récent (Chrome, Edge, Firefox).

## Installation avec XAMPP (Windows)

1. Copiez le dossier `bnb-local` dans `C:\xampp\htdocs\` (vous pouvez le renommer `bnb`).
2. Ouvrez le panneau XAMPP et démarrez **Apache** et **MySQL**.
3. Dans le navigateur, ouvrez `http://localhost/bnb-local/`. L’installation s’ouvre automatiquement.
4. Remplissez le formulaire :
   - **Base MySQL** : avec XAMPP, laissez `127.0.0.1`, port `3306`, utilisateur `root`, mot de passe vide. La base `bnb` est créée si elle n’existe pas.
   - **Données de départ** : voir ci-dessous.
   - **Super-admin** : votre nom, votre téléphone (ou e-mail) et un mot de passe. C’est votre accès à la Console.
5. Cliquez sur **Installer**. La page finale liste tous les accès créés.

Avec WAMP ou Laragon, c’est la même chose dans `www\`. Sur Linux ou Mac sans Apache, depuis le dossier : `php -S localhost:8000`, puis ouvrez `http://localhost:8000/` (MySQL doit être démarré).

## Données de départ

- **Base vide (données réelles)** : aucune boutique ni article. Vous créez vos vraies boutiques avec « Créer ma boutique », vous les validez dans la Console (Validations), puis vous ajoutez articles et livreurs.
- **Importer un export BNB** : reprend les données de la version en ligne. Dans la Console en ligne, connectez-vous en super-admin, allez dans **Forfaits et réglages**, puis **Exporter toutes les données (JSON)**. Choisissez ensuite ce fichier dans l’installation. Si l’import d’un gros fichier échoue, augmentez `upload_max_filesize` et `post_max_size` dans `php.ini`.
- **Données de démonstration** : 10 boutiques, 47 articles, des commandes et des livreurs fictifs, pour essayer toutes les fonctions.

Pour l’import et la démonstration, chaque propriétaire de compte et chaque membre de l’équipe BNB reçoit un accès avec le **mot de passe provisoire** choisi à l’installation. Son identifiant est le téléphone enregistré. Chacun peut ensuite changer son mot de passe (bouton « Mot de passe » dans le menu de gauche).

## Qui se connecte comment

| Espace | Adresse | Connexion |
|---|---|---|
| Market (clients) | `index.html` | Aucune |
| Espace boutique | `#pro` | Téléphone (ou e-mail) et mot de passe du propriétaire |
| Console BNB | `#console` | Téléphone (ou e-mail) et mot de passe d’un membre de l’équipe BNB |
| LivBNB Tracker | `#livbnb` | Nom du livreur et code à 4 chiffres (affiché dans la Console ou l’Espace boutique) |

Un propriétaire qui crée sa boutique avec « Créer ma boutique » choisit son mot de passe à la dernière étape. Il est connecté tout de suite.

**Tester avec un téléphone** : ouvrez `http://ADRESSE-IP-DU-PC/bnb-local/` depuis un téléphone connecté au même Wi-Fi. Autorisez Apache dans le pare-feu Windows si la page ne s’ouvre pas.

## Photos, liens partagés et boosts

- **Photos des articles** : le propriétaire les envoie depuis l’éditeur d’article (téléphone ou ordinateur), 6 au plus par article. Elles sont réduites dans le navigateur (1 280 pixels au plus), puis enregistrées dans `uploads/<établissement>/`. Une photo est obligatoire pour publier un article sur le Market. Le dossier `uploads/` doit être accessible en écriture par Apache.
- **Liens à partager** : chaque boutique a sa vitrine (`…/#b/<établissement>`) et chaque article sa page (`…/#a/<article>`). Les boutons « Partager » proposent WhatsApp, Facebook, X, Telegram, la copie du lien et une image prête pour Instagram, TikTok ou les statuts. Quand le site sera hébergé, indiquez son adresse dans la Console (Forfaits et réglages → Adresse publique du site) : les liens partagés l’utiliseront.
- **Boosts** : une boutique paie une formule depuis son portefeuille (module Partage et boost). L’équipe BNB lance le boost dans la Console : elle publie et sponsorise l’article sur les pages BNB des réseaux choisis, et l’article apparaît dans la rubrique « Sponsorisé » du Market jusqu’à la fin du boost. Si l’équipe refuse la demande, ou si la boutique l’annule avant le lancement, la boutique est remboursée. Les formules se règlent dans la Console.

Les photos de la version en ligne ne sont pas incluses dans l’export JSON : renvoyez-les depuis l’éditeur d’article après l’import.

## Gestion des données dans MySQL

Chaque collection de l’application a sa table, préfixée `bnb_` : `bnb_shops`, `bnb_products`, `bnb_orders`, `bnb_agents`, `bnb_wallet`, etc. Chaque ligne contient :

- des **colonnes indexées** pour chercher et faire des rapports (`shop_id`, `status`, `total`, `created`, `customer_phone`, `agent_id`…) ;
- la colonne **`data`** (JSON), qui contient le document complet tel que l’application l’utilise (variantes, articles d’une commande, historique, livraison…) ;
- `version` et `updated_at`, mis à jour à chaque enregistrement.

Tables techniques :

- `bnb_users` : accès à l’Espace boutique et à la Console. Les mots de passe sont hachés avec `password_hash`.
- `bnb_changes` : journal des modifications, qui sert aux mises à jour en direct. Il est purgé automatiquement après 3 jours.

Vues prêtes pour les rapports (phpMyAdmin, Excel, Power BI…) :

| Vue | Contenu |
|---|---|
| `bnb_v_commandes` | Toutes les commandes avec la boutique, le client, la livraison et le livreur |
| `bnb_v_ventes_par_jour` | Ventes livrées du Market par jour et par boutique |
| `bnb_v_caisse_par_jour` | Tickets de caisse par jour et par boutique |
| `bnb_v_soldes` | Solde du portefeuille de chaque boutique |
| `bnb_v_livraisons` | Livraisons LivBNB et leur état |
| `bnb_v_boosts` | Boosts demandés, en cours et terminés |

Exemples de requêtes :

```sql
-- Chiffre d'affaires livré du mois, par boutique
SELECT boutique, SUM(montant) AS total FROM bnb_v_ventes_par_jour
WHERE jour >= DATE_FORMAT(CURDATE(), '%Y-%m-01') GROUP BY boutique ORDER BY total DESC;

-- Commandes d'un client
SELECT num, boutique, statut, total, cree_le FROM bnb_v_commandes WHERE telephone LIKE '%81 234%';

-- Articles d'une boutique, avec un champ lu dans le JSON
SELECT name, price, JSON_EXTRACT(data, '$.variants') AS variantes FROM bnb_products WHERE shop_id = 's1';
```

Évitez de modifier les tables à la main pendant que l’application tourne. Si vous le faites, modifiez la colonne `data` (c’est elle que l’application lit). L’écran se met à jour au prochain rechargement de la page.

### Sauvegarde et restauration

```bash
# sauvegarde (XAMPP : C:\xampp\mysql\bin\mysqldump.exe)
mysqldump -u root bnb > sauvegarde-bnb.sql
# restauration
mysql -u root bnb < sauvegarde-bnb.sql
```

Sauvegardez aussi le dossier `uploads/` (photos des articles). L’export JSON de la Console (Forfaits et réglages) est une autre sauvegarde, réimportable avec l’installation (sans les photos).

### Mises à jour

Remplacez les fichiers par ceux de la nouvelle version en gardant `config.php`, `install.lock` et `uploads/`. Au premier chargement, l’API ajoute toute seule les nouvelles tables et vues à votre base.

### Réinstaller

Supprimez `config.php` et `install.lock` à la racine du dossier, puis rouvrez la page. Pour repartir de zéro sur la même base, cochez « Vider les tables BNB existantes ».

## Sécurité : à savoir avant d’aller plus loin

Cette version sert aux **tests en local**. Ce qui est en place :

- connexion par mot de passe à l’Espace boutique et à la Console ;
- un propriétaire ne peut modifier que les établissements de son compte ;
- seule l’équipe BNB modifie les réglages de la plateforme ;
- un visiteur non connecté ne peut que passer commande, écrire aux boutiques, laisser un avis vérifié, signaler et faire une réclamation. Il peut aussi baisser le stock à la commande, mais pas modifier un prix ;
- les codes des livreurs sont vérifiés par le serveur et ne sont envoyés qu’aux équipes connectées.

Ce qu’il reste à faire avant une mise en ligne :

- **Lecture des données** : elle reste ouverte. Les numéros des clients et les messages sont lisibles par l’API. Il faut la restreindre par rôle.
- **Calculs sensibles** : la création des commandes, la mise à jour du stock et le règlement des livraisons sont calculés par le navigateur. Il faut les déplacer côté serveur.
- **Connexion des membres d’équipe** : seuls les propriétaires et l’équipe BNB ont un accès. Les vendeurs et les caissiers n’ont pas encore le leur.
- **Services réels** : HTTPS, envoi de SMS (codes, mots de passe oubliés), connexion réelle à l’agrégateur Vippi, application Android LivBNB avec GPS.

## Dépannage

- **« Le serveur BNB ne répond pas »** : démarrez Apache (ou `php -S`) et MySQL.
- **« Base MySQL injoignable »** : vérifiez MySQL et les informations dans `config.php`.
- **Page blanche ou erreur 500** : consultez le journal PHP (XAMPP : `C:\xampp\apache\logs\error.log`).
- **Mot de passe oublié** : il n’y a pas encore d’écran de réinitialisation. Générez une empreinte avec `php -r "echo password_hash('NouveauMotDePasse', PASSWORD_DEFAULT);"`, puis collez-la dans la colonne `pass_hash` de la ligne concernée de `bnb_users` (phpMyAdmin).
