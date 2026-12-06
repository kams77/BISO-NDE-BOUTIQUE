<?php
/* Boutique nde Biso : installation locale (création des tables MySQL, données de départ, premiers accès). */
declare(strict_types=1);
require dirname(__DIR__) . '/api/lib.php';
ini_set('display_errors', '0');
@set_time_limit(300);

$root = bnb_root();
$lock = $root . '/install.lock';
$testDsn = getenv('BNB_TEST_DSN') ?: '';   // tests automatiques uniquement (SQLite)

function h($s): string { return htmlspecialchars((string)$s, ENT_QUOTES, 'UTF-8'); }
function page(string $title, string $body): never {
  echo '<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>' . h($title) . ' · Boutique nde Biso</title>
<style>
*{box-sizing:border-box}body{margin:0;font:16px/1.5 Poppins,system-ui,-apple-system,"Segoe UI",sans-serif;color:#1f2430;background:#f4f5f7}
main{max-width:760px;margin:0 auto;padding:32px 20px 60px}.brand{display:flex;align-items:center;gap:12px;font-weight:700;font-size:19px;margin-bottom:22px}
.brand i{display:grid;place-items:center;width:42px;height:42px;border-radius:12px;background:#d9480f;color:#fff;font-style:normal;font-size:13px}
h1{font-size:34px;line-height:1.1;letter-spacing:-.02em;margin:0 0 8px}h2{font-size:19px;margin:0 0 12px}p.lede{color:#5d6676;margin:0 0 24px}
.card{background:#fff;border:1px solid #e2e5ea;border-radius:16px;padding:22px;margin-bottom:16px}
label{display:grid;gap:5px;font-weight:600;font-size:14px;color:#3f4654;margin-bottom:12px}
input[type=text],input[type=password],input[type=number],input[type=file]{font:inherit;font-weight:400;padding:10px 12px;border:1px solid #d6dae1;border-radius:10px;background:#fff;width:100%}
input:focus{outline:3px solid rgba(217,72,15,.25);border-color:#d9480f}
.g2{display:grid;grid-template-columns:1fr 1fr;gap:0 14px}.g3{display:grid;grid-template-columns:2fr 1fr;gap:0 14px}
.opt{display:flex;gap:12px;align-items:flex-start;border:1px solid #e2e5ea;border-radius:12px;padding:12px 14px;margin-bottom:8px;font-weight:400;cursor:pointer}
.opt b{display:block}.opt span span{color:#5d6676;font-size:14px}.opt input{margin-top:4px}
.btn{display:inline-flex;align-items:center;gap:8px;border:0;border-radius:12px;background:#d9480f;color:#fff;font-family:inherit;font-weight:600;font-size:16px;padding:14px 22px;cursor:pointer;text-decoration:none}
.btn.sec{background:#2f3542}.err{background:#fef2f2;border:1px solid #fecaca;color:#991b1b;border-radius:12px;padding:12px 14px;margin-bottom:16px}
.ok{background:#f0fdf4;border:1px solid #bbf7d0;color:#14532d;border-radius:12px;padding:12px 14px;margin-bottom:16px}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:8px;border-bottom:1px solid #eef0f3}th{color:#5d6676;font-weight:600}
code,pre{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:13px}pre{background:#1f2430;color:#e5e7eb;padding:14px;border-radius:10px;overflow:auto}
small{color:#5d6676}@media(max-width:640px){.g2,.g3{grid-template-columns:1fr}}
</style></head><body><main><div class="brand"><i>BNB</i>Boutique nde Biso</div>' . $body . '</main></body></html>';
  exit;
}

if (is_file($lock)) {
  page('Déjà installé', '<h1>Déjà installé</h1><p class="lede">La plateforme est installée. Pour réinstaller, supprimez les fichiers <code>install.lock</code> et <code>config.php</code> à la racine du dossier, puis rechargez cette page.</p><a class="btn" href="../">Ouvrir Boutique nde Biso</a>');
}

$req = ['php' => version_compare(PHP_VERSION, '8.0.0', '>='), 'pdo_mysql' => extension_loaded('pdo_mysql'), 'json' => function_exists('json_encode'), 'writable' => is_writable($root)];
$v = array_merge(['host' => '127.0.0.1', 'port' => '3306', 'name' => 'bnb', 'user' => 'root', 'pass' => '', 'mode' => 'vide', 'aname' => '', 'alogin' => '', 'apass' => '', 'tpass' => '', 'wipe' => ''], $_POST);
$error = '';

if (($_SERVER['REQUEST_METHOD'] ?? '') === 'POST') {
  try {
    if (!$testDsn && !$req['pdo_mysql']) throw new RuntimeException('L’extension PHP pdo_mysql est absente : activez-la dans php.ini.');
    if (!preg_match('/^[A-Za-z0-9_]{1,64}$/', $v['name'])) throw new RuntimeException('Nom de base invalide (lettres, chiffres et _ uniquement).');
    if (trim($v['aname']) === '' || strlen(bnb_login_key($v['alogin'])) < 6) throw new RuntimeException('Indiquez le nom et le téléphone (ou l’e-mail) du super-admin.');
    if (strlen($v['apass']) < 8) throw new RuntimeException('Le mot de passe du super-admin doit contenir au moins 8 caractères.');
    if ($v['mode'] !== 'vide' && strlen($v['tpass']) < 8) throw new RuntimeException('Choisissez un mot de passe provisoire d’au moins 8 caractères pour les comptes importés.');

    /* 1. données de départ */
    $src = null; $shift = 0;
    if ($v['mode'] === 'demo') {
      $src = json_decode((string)file_get_contents(__DIR__ . '/demo.json'), true);
      if (!$src) throw new RuntimeException('Fichier install/demo.json illisible.');
      $shift = (int)(microtime(true) * 1000) - (int)($src['seedNow'] ?? 0);
      $cols = $src; unset($cols['seedNow'], $cols['config']);
      $src = ['config' => $src['config'] ?? null, 'collections' => $cols];
    } elseif ($v['mode'] === 'import') {
      if (empty($_FILES['file']['tmp_name']) || !is_uploaded_file($_FILES['file']['tmp_name'])) throw new RuntimeException('Choisissez le fichier d’export (.json) à importer.');
      $src = json_decode((string)file_get_contents($_FILES['file']['tmp_name']), true);
      if (!is_array($src) || ($src['format'] ?? '') !== 'bnb-export' || !is_array($src['collections'] ?? null)) throw new RuntimeException('Ce fichier n’est pas un export Boutique nde Biso (format bnb-export).');
    } else {
      $demo = json_decode((string)file_get_contents(__DIR__ . '/demo.json'), true);
      $src = ['config' => $demo['config'] ?? null, 'collections' => []];
    }

    /* 2. base et tables */
    $cfg = $testDsn ? ['dsn' => $testDsn] : ['host' => $v['host'], 'port' => (int)$v['port'], 'name' => $v['name'], 'user' => $v['user'], 'pass' => $v['pass']];
    if (!$testDsn) {
      try {
        $srv = new PDO(sprintf('mysql:host=%s;port=%d;charset=utf8mb4', $v['host'], (int)$v['port']), $v['user'], $v['pass'], [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION]);
        $srv->exec('CREATE DATABASE IF NOT EXISTS `' . $v['name'] . '` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci');
      } catch (PDOException $e) {
        if (str_contains($e->getMessage(), '2002') || str_contains($e->getMessage(), 'Connection refused')) throw new RuntimeException('MySQL ne répond pas sur ' . $v['host'] . ':' . $v['port'] . ' : démarrez MySQL (XAMPP, WAMP, Laragon…) puis réessayez.');
        if (str_contains($e->getMessage(), '1045')) throw new RuntimeException('Accès MySQL refusé : vérifiez l’utilisateur et le mot de passe.');
      }
    }
    $p = bnb_pdo($cfg);
    $drv = bnb_driver($p);
    foreach (bnb_schema($drv) as $q) $p->exec($q);
    $count = (int)$p->query('SELECT COUNT(*) FROM ' . bnb_t('shops'))->fetchColumn() + (int)$p->query('SELECT COUNT(*) FROM ' . bnb_t('users'))->fetchColumn();
    if ($count > 0 && !$v['wipe']) throw new RuntimeException('Cette base contient déjà des données BNB. Cochez « Vider les tables BNB existantes » pour les remplacer, ou choisissez une autre base.');
    if ($count > 0) foreach (array_merge(array_keys(BNB_COLS), ['changes', 'users']) as $c) $p->exec('DELETE FROM ' . bnb_t($c));

    /* 3. import */
    $p->beginTransaction();
    $n = 0;
    if (!empty($src['config'])) { $c = $src['config']; unset($c['id']); bnb_put($p, 'config', 'platform', $c); }
    foreach ($src['collections'] as $col => $docs) {
      if (!bnb_valid_col($col) || $col === 'config' || !is_array($docs)) continue;
      foreach ($docs as $d) {
        if (!is_array($d) || empty($d['id']) || !bnb_valid_id((string)$d['id'])) continue;
        if ($shift) $d = bnb_shift_doc($d, $shift);
        bnb_put($p, $col, (string)$d['id'], $d); $n++;
      }
    }

    /* 4. accès */
    $made = []; $used = [];
    $add = function (array $u) use ($p, &$made, &$used) {
      $k = bnb_login_key($u['login']);
      if (strlen($k) < 6 || isset($used[$k])) return false;
      bnb_user_create($p, $u); $used[$k] = 1;
      $made[] = ['login' => $u['login'], 'name' => $u['name'], 'what' => $u['what'], 'pw' => $u['shown']];
      return true;
    };
    $admins = $src['collections']['admins'] ?? [];
    $superId = null;
    foreach ($admins as $a) if (!empty($a['phone']) && bnb_login_key($a['phone']) === bnb_login_key($v['alogin'])) $superId = $a['id'];
    if (!$superId) { $superId = 'adm' . bin2hex(random_bytes(3)); bnb_put($p, 'admins', $superId, ['name' => trim($v['aname']), 'role' => 'super', 'phone' => trim($v['alogin'])]); }
    $add(['login' => $v['alogin'], 'name' => trim($v['aname']), 'password' => $v['apass'], 'kind' => 'admin', 'role' => 'super', 'admin_id' => $superId, 'what' => 'Super-admin (Console)', 'shown' => 'celui que vous avez choisi']);
    if ($v['mode'] !== 'vide') {
      foreach ($admins as $a) if ($a['id'] !== $superId && !empty($a['phone'])) $add(['login' => $a['phone'], 'name' => $a['name'] ?? 'Équipe BNB', 'password' => $v['tpass'], 'kind' => 'admin', 'role' => $a['role'] ?? 'support', 'admin_id' => $a['id'], 'what' => 'Console · ' . ($a['role'] ?? ''), 'shown' => 'provisoire']);
      $accIds = [];
      foreach (($src['collections']['accounts'] ?? []) as $a) { $accIds[$a['id']] = 1; if (!empty($a['phone'])) $add(['login' => $a['phone'], 'name' => $a['owner'] ?? $a['name'] ?? 'Propriétaire', 'password' => $v['tpass'], 'kind' => 'shop', 'role' => 'proprietaire', 'account_id' => $a['id'], 'what' => 'Espace boutique · ' . ($a['name'] ?? ''), 'shown' => 'provisoire']); }
      foreach (($src['collections']['shops'] ?? []) as $s) if ((empty($s['accountId']) || !isset($accIds[$s['accountId']])) && !empty($s['phone'])) $add(['login' => $s['phone'], 'name' => $s['name'] ?? 'Boutique', 'password' => $v['tpass'], 'kind' => 'shop', 'role' => 'proprietaire', 'shop_id' => $s['id'], 'what' => 'Espace boutique · ' . ($s['name'] ?? ''), 'shown' => 'provisoire']);
    }
    $p->commit();

    /* 5. configuration et verrou */
    $php = "<?php\n/* Boutique nde Biso : connexion MySQL (créé par l'installation). */\nreturn " . var_export($cfg, true) . ";\n";
    $wrote = @file_put_contents($root . '/config.php', $php) !== false;
    if ($wrote) { @file_put_contents($lock, date('c')); @file_put_contents($root . '/schema.version', BNB_SCHEMA_VERSION); }

    $rows = implode('', array_map(fn($m) => '<tr><td><code>' . h($m['login']) . '</code></td><td>' . h($m['name']) . '</td><td>' . h($m['what']) . '</td><td>' . h($m['pw']) . '</td></tr>', $made));
    page('Installation terminée', '<h1>Installation terminée</h1><p class="lede">' . h($n) . ' enregistrements importés dans la base <code>' . h($testDsn ? 'test' : $v['name']) . '</code>.</p>'
      . ($wrote ? '<div class="ok">Le fichier <code>config.php</code> est créé et l’installation est verrouillée.</div>' : '<div class="err">Impossible d’écrire <code>config.php</code> : créez-le à la racine du dossier avec le contenu ci-dessous, puis créez un fichier vide <code>install.lock</code>.</div><pre>' . h($php) . '</pre>')
      . '<div class="card"><h2>Accès créés</h2><table><thead><tr><th>Identifiant</th><th>Nom</th><th>Accès</th><th>Mot de passe</th></tr></thead><tbody>' . $rows . '</tbody></table>'
      . ($v['mode'] !== 'vide' ? '<p><small>Les comptes importés utilisent le mot de passe provisoire : chacun peut le changer depuis son espace (bouton « Mot de passe »). Les livreurs gardent leur code LivBNB.</small></p>' : '') . '</div>'
      . '<a class="btn" href="../">Ouvrir Boutique nde Biso</a> <a class="btn sec" href="../#console">Ouvrir la Console</a>');
  } catch (Throwable $e) {
    if (isset($p) && $p->inTransaction()) $p->rollBack();
    $error = $e instanceof PDOException ? 'Erreur MySQL : ' . $e->getMessage() : $e->getMessage();
  }
}

$chk = fn($ok, $t) => '<li>' . ($ok ? '✅' : '❌') . ' ' . h($t) . '</li>';
$opt = fn($k, $t, $d) => '<label class="opt"><input type="radio" name="mode" value="' . $k . '"' . ($v['mode'] === $k ? ' checked' : '') . '><span><b>' . h($t) . '</b><span>' . h($d) . '</span></span></label>';
page('Installation', '<h1>Installer Boutique nde Biso</h1><p class="lede">Création des tables MySQL, choix des données de départ et des premiers accès. Comptez une minute.</p>'
  . ($error ? '<div class="err">' . h($error) . '</div>' : '')
  . '<div class="card"><h2>Vérifications</h2><ul style="margin:0;padding-left:18px">' . $chk($req['php'], 'PHP 8 ou plus récent (' . PHP_VERSION . ')') . $chk($req['pdo_mysql'], 'Extension pdo_mysql') . $chk($req['writable'], 'Dossier accessible en écriture (pour créer config.php)') . '</ul></div>'
  . '<form method="post" enctype="multipart/form-data">'
  . '<div class="card"><h2>Base MySQL</h2><div class="g3"><label>Serveur<input type="text" name="host" value="' . h($v['host']) . '"></label><label>Port<input type="number" name="port" value="' . h($v['port']) . '"></label></div>'
  . '<div class="g2"><label>Nom de la base<input type="text" name="name" value="' . h($v['name']) . '"></label><label>Utilisateur<input type="text" name="user" value="' . h($v['user']) . '" autocomplete="off"></label></div>'
  . '<label>Mot de passe MySQL <small>(vide par défaut avec XAMPP)</small><input type="password" name="pass" value="' . h($v['pass']) . '" autocomplete="off"></label>'
  . '<label class="opt" style="margin:0"><input type="checkbox" name="wipe" value="1"' . ($v['wipe'] ? ' checked' : '') . '><span><b>Vider les tables BNB existantes</b><span>Seulement si vous réinstallez sur une base déjà utilisée par BNB.</span></span></label></div>'
  . '<div class="card"><h2>Données de départ</h2>'
  . $opt('vide', 'Base vide : vos données réelles', 'Aucune boutique ni article : vous créez vos vraies boutiques, articles et livreurs.')
  . $opt('import', 'Importer un export BNB', 'Fichier .json créé depuis la Console en ligne (Forfaits et réglages → Exporter toutes les données).')
  . $opt('demo', 'Données de démonstration', '10 boutiques, 47 articles, commandes et livreurs fictifs, pour essayer toutes les fonctions.')
  . '<label style="margin-top:10px">Fichier d’export (si « Importer »)<input type="file" name="file" accept=".json,application/json"></label>'
  . '<label>Mot de passe provisoire des comptes importés <small>(import ou démonstration, 8 caractères au moins)</small><input type="password" name="tpass" value="' . h($v['tpass']) . '" autocomplete="new-password"></label></div>'
  . '<div class="card"><h2>Super-admin de la Console</h2><label>Nom<input type="text" name="aname" value="' . h($v['aname']) . '" placeholder="Ex. : Direction BNB"></label>'
  . '<div class="g2"><label>Téléphone ou e-mail (identifiant)<input type="text" name="alogin" value="' . h($v['alogin']) . '" placeholder="+243 81 …"></label><label>Mot de passe (8 caractères au moins)<input type="password" name="apass" value="" autocomplete="new-password"></label></div></div>'
  . '<button class="btn" type="submit">Installer</button></form>');
