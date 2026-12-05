// Reconstruit la version locale à la racine du dépôt à partir des sources.
// Étapes : node gen_seed.js (données de démo) → node build.js (sources/index.html) → node build-local.js
const fs = require('fs'), path = require('path'), { execFileSync } = require('child_process');
const here = __dirname, root = path.join(here, '..');
let html = fs.readFileSync(path.join(here, 'index.html'), 'utf8');
const i = html.lastIndexOf('<script>');
if (i < 0) throw new Error('script principal introuvable');
html = html.slice(0, i) + '<script src="bnb-local.js"></script>\n' + html.slice(i);
fs.writeFileSync(path.join(root, 'index.html'), html);
fs.copyFileSync(path.join(here, 'seed.json'), path.join(root, 'install', 'demo.json'));
try {
  const lib = path.join(root, 'api', 'lib.php').replace(/\\/g, '/');
  const sql = execFileSync('php', ['-r', `require "${lib}"; echo "-- Boutique nde Biso : schéma MySQL / MariaDB (généré par api/lib.php)\\n-- L’installateur (install/) crée ces tables automatiquement.\\n\\n".implode(";\\n\\n", bnb_schema("mysql")).";\\n";`], { encoding: 'utf8' });
  fs.writeFileSync(path.join(root, 'install', 'schema.sql'), sql);
} catch (e) { console.warn('PHP introuvable : install/schema.sql n’a pas été régénéré.'); }
console.log('Version locale reconstruite :', path.join(root, 'index.html'));
