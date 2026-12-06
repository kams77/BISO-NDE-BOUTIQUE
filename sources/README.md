# Sources de Boutique nde Biso

L’application tient dans un seul fichier, `src.html` (HTML, CSS et JavaScript). Les données de démonstration sont générées par `gen_seed.js`.

Pour reconstruire la version locale à la racine du dépôt (Node.js 18 ou plus récent, PHP facultatif pour régénérer `install/schema.sql`) :

```bash
cd sources
node gen_seed.js      # données de démonstration → seed.json
node build.js         # src.html + seed.json → index.html (version autonome, données en mémoire)
node build-local.js   # index.html → ../index.html (version locale PHP/MySQL)
```

- `src.html` fonctionne seul : sans serveur, l’application démarre avec les données de démonstration en mémoire. Avec `bnb-local.js` (version locale), elle lit et enregistre dans MySQL via `api/`.
- Le schéma MySQL est défini dans `../api/lib.php` (constante `BNB_COLS`) : pour indexer un nouveau champ ou ajouter une collection, ajoutez-la là et augmentez `BNB_SCHEMA_VERSION` ; l’API crée les nouvelles tables et vues au premier chargement. Une colonne ajoutée à une table existante se crée à la main (`ALTER TABLE`).
- Les fichiers de LivBNB installable (`livbnb.webmanifest`, `sw.js`, `icons/`) sont à la racine du dépôt ; l’application Android est dans `livbnb-android/`.
