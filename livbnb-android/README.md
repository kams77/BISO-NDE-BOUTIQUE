# LivBNB Tracker : application Android (Kotlin)

Application des livreurs Boutique nde Biso. Elle affiche l’écran livreur de la plateforme BNB (`…/livbnb/`) en plein écran et lui ajoute ce qu’une page web ne sait pas bien faire sur un téléphone :

- **le GPS réel** : pendant que le livreur est en ligne, un service au premier plan lit sa position (GPS et réseau) et l’envoie au serveur BNB (`/api/livbnb/position/`, avec le jeton remis au livreur à sa connexion) : à chaque déplacement, et toutes les 20 secondes même à l’arrêt. Le client, la boutique et BNB voient le livreur bouger sur la vraie carte, et BNB propose les missions au livreur le plus proche ;
- **les missions même écran éteint** (2.1) : la réponse du serveur indique la mission en cours. Une nouvelle mission sonne et vibre même téléphone en poche ; la notification permanente affiche l’étape (« BNB-1015 · En route vers Limete ») ;
- **la navigation guidée** (2.1) : « Itinéraire vers la boutique » et « Itinéraire vers le client » ouvrent Google Maps en navigation (mode deux-roues pour une moto, voiture, vélo ou à pied selon le livreur) ;
- **l’écran reste allumé** pendant une livraison (2.1) ;
- **la batterie** (2.1) : si Android peut couper l’application écran éteint (fréquent sur Tecno, Infinix, itel…), l’écran LivBNB propose d’autoriser LivBNB sans restriction ;
- **le réseau** : sans connexion, une page « Serveur injoignable » s’affiche et se recharge seule quand le réseau revient ;
- **le réglage du serveur** : au premier lancement, le livreur (ou le responsable) saisit l’adresse du serveur BNB. L’application vérifie qu’il répond.

Le reste (connexion du livreur, missions, « Je prends la main », validation) est l’écran LivBNB de la plateforme : une mise à jour du site met donc l’application à jour, sans réinstaller.

## Obtenir l’APK sans rien installer (GitHub Actions)

À chaque modification de ce dossier poussée sur GitHub (branches main et django), l’APK est construit automatiquement :

1. Ouvrez le dépôt sur GitHub, onglet **Actions**, workflow **LivBNB Android**.
2. Ouvrez la dernière exécution marquée d’une coche verte.
3. En bas, section **Artifacts**, téléchargez **livbnb-apk** (un zip qui contient `livbnb.apk`).

Pour garder une version : **Releases → Draft a new release**, choisissez une étiquette (par exemple `livbnb-v1.0.0`) et publiez. L’APK est construit et joint à la release quelques minutes plus tard.

Bouton **Run workflow** (onglet Actions) : relance la construction à la main.

## Installer sur le téléphone du livreur

1. Copiez `livbnb.apk` sur le téléphone (câble USB, WhatsApp, Google Drive…), ou déposez-le sur le serveur BNB dans `media/telechargements/livbnb.apk` : l’écran de connexion de LivBNB Tracker affiche alors le bouton « Télécharger l’application Android (APK) ».
2. Ouvrez le fichier sur le téléphone. Android demande d’autoriser l’installation depuis cette source (Chrome, Fichiers…) : acceptez.
3. Ouvrez **LivBNB**, saisissez l’adresse du serveur BNB :
   - test local : l’adresse IP du PC où tourne BNB (`python manage.py runserver 0.0.0.0:8000`), sur le même Wi-Fi, par exemple `http://192.168.1.15:8000/` (commande `ipconfig` sur le PC, ligne « Adresse IPv4 ») ;
   - site hébergé : son adresse, par exemple `https://bnb.example.cd/`.
4. Choisissez votre nom, tapez votre code à 4 chiffres, passez **En ligne** et autorisez la localisation et les notifications.

Android 8.0 ou plus récent. La notification « LivBNB : position partagée » reste affichée tant que le livreur est en ligne : c’est obligatoire sur Android pour lire le GPS en continu, et cela empêche le téléphone d’arrêter l’application.

## Construire avec Android Studio

1. Installez Android Studio (version Ladybug 2024.2 ou plus récente).
2. **File → Open**, choisissez le dossier `livbnb-android`. Android Studio télécharge Gradle et les outils Android (connexion Internet nécessaire la première fois).
3. Branchez un téléphone en mode développeur, ou lancez un émulateur, puis **Run ▶**.
4. APK de test : **Build → Build App Bundle(s) / APK(s) → Build APK(s)**. Il se trouve dans `app/build/outputs/apk/debug/`.

En ligne de commande (JDK 17 et SDK Android installés) : `./gradlew assembleDebug` (Windows : `gradlew.bat assembleDebug`).

## Publier sur le Play Store

L’APK de test (debug) suffit pour installer l’application sur les téléphones des livreurs. Pour le Play Store :

1. Créez un compte développeur Google Play (25 $, une seule fois).
2. Dans Android Studio : **Build → Generate Signed App Bundle / APK**, créez une clé de signature et **gardez-la précieusement** (sans elle, plus de mise à jour possible). Ne la mettez jamais sur GitHub.
3. Envoyez le fichier `.aab` dans la Play Console. Google demande une page de confidentialité qui explique l’usage de la position (suivi des livraisons pendant que le livreur est en ligne) et la déclaration du service de localisation au premier plan.
4. Avant la mise en ligne, hébergez BNB en **HTTPS** et passez `cleartextTrafficPermitted` à `false` dans `app/src/main/res/xml/network_security_config.xml`.

## Organisation du code

| Fichier | Rôle |
|---|---|
| `MainActivity.kt` | WebView plein écran sur `…/livbnb/`, permissions, page « serveur injoignable » |
| `NativeBridge.kt` | Pont appelé par la page (`window.LivBNBNative`) : démarrer ou arrêter le suivi, notifier, état du GPS |
| `LocationService.kt` | Service au premier plan : GPS et envoi de la position au serveur |
| `SetupActivity.kt` | Saisie et vérification de l’adresse du serveur BNB |
| `Notifs.kt` | Canaux et notifications (missions, position partagée) |
| `Prefs.kt` | Réglages enregistrés sur le téléphone |

Paquet Android : `cd.bisondeboutique.livbnb`. Version : `versionCode` et `versionName` dans `app/build.gradle.kts` (augmentez `versionCode` à chaque nouvelle version).
