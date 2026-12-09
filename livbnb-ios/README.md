# LivBNB pour iPhone

Application des livreurs Boutique nde Biso sur iPhone : l'écran LivBNB du serveur BNB (même page que sur Android et
dans le navigateur) avec la position GPS envoyée en arrière-plan pendant que le livreur est en ligne, la notification
des nouvelles missions, la navigation guidée (Google Maps ou Plans) et la photo du colis remis.

- Connexion chiffrée obligatoire : l'adresse du serveur doit être en `https://` (règles de sécurité d'iOS, ATS).
- Langue : celle de l'iPhone (français, lingala, swahili, anglais) ; l'écran LivBNB suit la langue choisie sur la page.

## Construire

Le projet Xcode est produit par [XcodeGen](https://github.com/yonaskolb/XcodeGen) à partir de `project.yml` :

```sh
brew install xcodegen
cd livbnb-ios && xcodegen generate
open LivBNB.xcodeproj
```

Adresse du serveur intégrée (facultatif, le livreur n'a rien à saisir) : réglage `LIVBNB_SERVER` de la cible
(Build Settings), par exemple `https://bnb.example.cd/`.

La CI (`.github/workflows/livbnb-ios.yml`) construit l'application pour le simulateur à chaque envoi : c'est la
vérification que le code compile. Elle ne peut pas signer l'application sans le compte Apple de BNB.

## Publier sur l'App Store

1. Compte Apple Developer de BNB (99 $ par an), identifiant `cd.bisondeboutique.livbnb` créé dans « Certificates,
   Identifiers & Profiles ».
2. Dans Xcode : cible LivBNB → Signing & Capabilities → choisir l'équipe BNB (signature automatique).
3. Product → Archive, puis Distribute App → App Store Connect.
4. Fiche App Store : expliquer l'usage de la position « toujours » (suivi pendant les livraisons, jamais hors ligne),
   fournir un compte livreur de démonstration à l'équipe de vérification d'Apple.
