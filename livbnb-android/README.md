# LivBNB Tracker : application Android (Kotlin)

Application des livreurs Boutique nde Biso, version finale **3.0.0**. Elle affiche l’écran livreur de la plateforme BNB (`…/livbnb/`) en plein écran et lui ajoute ce qu’une page web ne sait pas bien faire sur un téléphone :

- **le GPS réel** : pendant que le livreur est en ligne, un service au premier plan lit sa position (GPS, réseau et, sur Android 12 et plus, position combinée) et l’envoie au serveur BNB (`/api/livbnb/position/`, avec le jeton remis au livreur à sa connexion) : à chaque déplacement, et toutes les 20 secondes même à l’arrêt. Le client, la boutique et BNB voient le livreur bouger sur la carte, et BNB propose les missions au livreur le plus proche ;
- **les missions même écran éteint** : la réponse du serveur indique la mission en cours. Une nouvelle mission sonne et vibre même téléphone en poche ; la notification permanente affiche l’étape (« BNB-1015 · En route vers Limete ») ;
- **la navigation guidée** : « Itinéraire vers la boutique » et « Itinéraire vers le client » lancent la navigation de Google Maps (deux-roues pour une moto, voiture, vélo ou à pied selon le livreur), ou l’application de cartes du téléphone. La page ne contient aucun lien vers un autre site ;
- **l’écran reste allumé** pendant une livraison ;
- **la batterie** : si Android peut couper l’application écran éteint (fréquent sur Tecno, Infinix, itel…), l’écran LivBNB propose d’autoriser LivBNB sans restriction ;
- **le réseau** : sans connexion, une page « Serveur injoignable » s’affiche et se recharge seule quand le réseau revient ;
- **les mises à jour** : quand une version plus récente est déposée sur le serveur BNB, l’écran LivBNB affiche « Nouvelle version » ; un bouton la télécharge et ouvre l’installateur d’Android ;
- **le réglage du serveur** : au premier lancement, le livreur (ou le responsable) saisit l’adresse du serveur BNB et l’application vérifie qu’il répond. L’adresse peut aussi être intégrée à l’application (variable `LIVBNB_SERVER`) : rien à saisir.

Le reste (connexion du livreur, missions, « Je prends la main », validation) est l’écran LivBNB de la plateforme : une mise à jour du site met donc l’application à jour, sans réinstaller.

## Nouveautés de la version 3.0.0

- **Signature stable** : la version finale est signée avec la clé de Boutique nde Biso. Les versions suivantes s’installent par-dessus, sans désinstaller ni perdre la connexion du livreur.
- **Android 8 à 10** (Tecno, itel, Infinix…) : l’application ne s’arrête plus quand le livreur coupe ou rallume la localisation.
- **Android 15** : l’écran ne passe plus sous la barre d’état ni sous la barre de navigation.
- **Suivi plus solide** : si Android relance le service (mémoire pleine), le suivi reprend seul ; le jeton de position se renouvelle chaque jour, le suivi ne s’arrête plus au bout de 7 jours.
- **Retour** : à l’écran principal, la touche Retour met LivBNB en arrière-plan au lieu de le fermer (le suivi continue).
- **Sécurité** : version finale non déboguable, code réduit (R8), pas de sauvegarde cloud de la session du livreur, WebView sans accès aux fichiers du téléphone.
- **Robustesse** : si le moteur du WebView s’arrête, l’écran se reconstruit au lieu de fermer l’application ; les téléchargements fonctionnent.
- **Mise à jour depuis le serveur BNB** (voir plus bas).
- **Version de test séparée** : la version de test s’appelle « LivBNB test » et s’installe à côté de la version finale.

## Signature (une seule fois)

La clé de signature (`livbnb-release.jks`) prouve à Android que chaque mise à jour vient bien de Boutique nde Biso. **Gardez-la précieusement, avec ses mots de passe, hors de GitHub** (clé USB et coffre de mots de passe, par exemple) : sans elle, impossible de publier une mise à jour qui s’installe par-dessus.

Pour que GitHub Actions signe les versions suivantes avec cette clé, ajoutez quatre secrets au dépôt :

1. Sur GitHub, ouvrez le dépôt, puis **Settings → Secrets and variables → Actions → New repository secret**.
2. Créez :
   - `LIVBNB_KEYSTORE_B64` : le contenu du fichier `livbnb-release.jks.b64` (la clé encodée en base64 ; sous Windows : `certutil -encodehex -f livbnb-release.jks livbnb-release.jks.b64 0x40000001`) ;
   - `LIVBNB_KEYSTORE_PASSWORD` : le mot de passe de la clé ;
   - `LIVBNB_KEY_ALIAS` : `livbnb` ;
   - `LIVBNB_KEY_PASSWORD` : le même mot de passe.
3. Facultatif, onglet **Variables** : `LIVBNB_SERVER` = adresse du serveur BNB en ligne (par exemple `https://bnb.example.cd/`). L’application l’utilisera sans rien demander au livreur.

Sans ces secrets, le workflow fournit seulement la version de test et une version finale non signée.

## Obtenir l’APK (GitHub Actions)

À chaque modification de ce dossier poussée sur GitHub (branches main et django), l’APK est construit automatiquement :

1. Ouvrez le dépôt sur GitHub, onglet **Actions**, workflow **LivBNB Android**.
2. Ouvrez la dernière exécution marquée d’une coche verte.
3. En bas, section **Artifacts**, téléchargez **livbnb-apk** : `livbnb.apk` (version finale signée) et `livbnb-test.apk` (version de test).

Pour garder une version : **Releases → Draft a new release**, choisissez une étiquette (par exemple `livbnb-v3.0.0`) et publiez. L’APK signé est joint à la release quelques minutes plus tard.

Avant chaque nouvelle version, augmentez `versionCode` (et `versionName`) dans `app/build.gradle.kts` : Android n’installe une mise à jour que si son `versionCode` est plus grand.

## Déposer l’application sur le serveur BNB

Sur le PC ou le serveur où tourne BNB :

```
python manage.py bnb_livbnb_apk C:\Users\moi\Downloads\livbnb.apk
```

La commande lit la version dans l’APK et le range dans `media/telechargements/`. Ensuite :

- l’écran de connexion de LivBNB (dans un navigateur) affiche « Télécharger l’application Android 3.0.0 (APK) » ;
- les téléphones qui ont déjà LivBNB 3.0 ou plus affichent « Nouvelle version » quand l’APK déposé est plus récent, et l’installent en un geste (Android demande une fois d’autoriser LivBNB à installer des applications).

## Installer sur le téléphone du livreur

1. Si le téléphone a une ancienne version de test de LivBNB (2.1 ou avant), **désinstallez-la d’abord** : elle était signée avec une clé de test.
2. Ouvrez sur le téléphone l’écran LivBNB du serveur (`…/livbnb/`) dans Chrome et touchez « Télécharger l’application Android », ou copiez `livbnb.apk` sur le téléphone (câble USB, WhatsApp, Google Drive…).
3. Ouvrez le fichier. Android demande d’autoriser l’installation depuis cette source (Chrome, Fichiers…) : acceptez.
4. Ouvrez **LivBNB**, saisissez l’adresse du serveur BNB (si elle n’est pas intégrée) :
   - test local : l’adresse IP du PC où tourne BNB (`python manage.py runserver 0.0.0.0:8000`), sur le même Wi-Fi, par exemple `http://192.168.1.15:8000/` (commande `ipconfig` sur le PC, ligne « Adresse IPv4 ») ;
   - site hébergé : son adresse, par exemple `https://bnb.example.cd/`.
5. Choisissez votre nom, tapez votre code à 4 chiffres, passez **En ligne** et autorisez la localisation et les notifications. Si l’écran propose « Autoriser LivBNB sans restriction de batterie », acceptez.

Android 8.0 ou plus récent. La notification « LivBNB : position partagée » reste affichée tant que le livreur est en ligne : c’est obligatoire sur Android pour lire le GPS en continu, et cela empêche le téléphone d’arrêter l’application.

## Essai automatique sur émulateur

Le workflow **LivBNB essai Android** démarre un serveur BNB de démonstration et l’application sur deux émulateurs (Android 10 et Android 15) : connexion du livreur, mission proposée puis acceptée, position GPS reçue par le serveur, itinéraire, arrière-plan, localisation coupée puis rallumée, mise à jour proposée, serveur injoignable puis retour du réseau. Les captures d’écran et le rapport se téléchargent dans les Artifacts de l’exécution (`livbnb-essai-api29`, `livbnb-essai-api35`).

## Construire avec Android Studio

1. Installez Android Studio (version Ladybug 2024.2 ou plus récente).
2. **File → Open**, choisissez le dossier `livbnb-android`. Android Studio télécharge Gradle et les outils Android (connexion Internet nécessaire la première fois).
3. Branchez un téléphone en mode développeur, ou lancez un émulateur, puis **Run ▶** (version de test « LivBNB test »).
4. Version finale signée : **Build → Generate Signed App Bundle / APK**, choisissez `livbnb-release.jks`, alias `livbnb`. Ou en ligne de commande, avec la clé :
   `./gradlew assembleDirectRelease bundlePlayRelease -PLIVBNB_KEYSTORE=/chemin/livbnb-release.jks -PLIVBNB_KEYSTORE_PASSWORD=…`
   (Windows : `gradlew.bat …`). L’APK est dans `app/build/outputs/apk/release/`.

## Publier sur le Play Store

L’APK signé suffit pour installer l’application sur les téléphones des livreurs. Pour le Play Store :

1. Créez un compte développeur Google Play (25 $, une seule fois).
2. Construisez un App Bundle signé : `./gradlew bundleRelease -PLIVBNB_KEYSTORE=…` (fichier `.aab` dans `app/build/outputs/bundle/release/`).
3. Envoyez le `.aab` dans la Play Console. Google demande une page de confidentialité qui explique l’usage de la position (suivi des livraisons pendant que le livreur est en ligne) et la déclaration du service de localisation au premier plan. Le Play Store refuse la permission d’installer des mises à jour (`REQUEST_INSTALL_PACKAGES`) : retirez-la du manifeste pour cette version, le Play Store se charge des mises à jour.
4. Avant la mise en ligne, hébergez BNB en **HTTPS** et passez `cleartextTrafficPermitted` à `false` dans `app/src/main/res/xml/network_security_config.xml`.

## Organisation du code

| Fichier | Rôle |
|---|---|
| `MainActivity.kt` | WebView plein écran sur `…/livbnb/`, permissions, navigation guidée, téléchargements et mise à jour, page « serveur injoignable » |
| `NativeBridge.kt` | Pont appelé par la page (`window.LivBNBNative`) : suivi, état du GPS, notifications, itinéraire, mise à jour |
| `LocationService.kt` | Service au premier plan : GPS et envoi de la position au serveur |
| `SetupActivity.kt` | Saisie et vérification de l’adresse du serveur BNB |
| `Notifs.kt` | Canaux et notifications (missions, position partagée) |
| `Prefs.kt` | Réglages enregistrés sur le téléphone |

Paquet Android : `cd.bisondeboutique.livbnb` (version de test : `cd.bisondeboutique.livbnb.test`). Version : `versionCode` et `versionName` dans `app/build.gradle.kts`.
