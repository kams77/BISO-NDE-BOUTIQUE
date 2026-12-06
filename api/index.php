<?php
/* Boutique nde Biso : API locale (PHP 8 + MySQL/MariaDB). */
declare(strict_types=1);
require __DIR__ . '/lib.php';

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
header('X-Content-Type-Options: nosniff');
ini_set('display_errors', '0');

function out($data, int $code = 200): never { http_response_code($code); echo json_encode($data, JSON_UNESCAPED_UNICODE | JSON_PRESERVE_ZERO_FRACTION); exit; }
function err(int $code, string $e, string $msg = ''): never { out(['error' => $e, 'message' => $msg], $code); }

set_exception_handler(function (Throwable $e) { error_log('[BNB] ' . $e->getMessage()); http_response_code(500); echo json_encode(['error' => 'server', 'message' => 'Erreur du serveur : consultez le journal PHP.']); });
if (!bnb_config()) err(503, 'not_installed', 'Lancez l’installation : install/');

session_name('bnbsid');
session_set_cookie_params(['httponly' => true, 'samesite' => 'Lax', 'path' => '/']);
session_start();

$a = $_GET['a'] ?? '';
$isPost = ($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'POST';
if ($isPost && ($_SERVER['HTTP_X_BNB'] ?? '') !== '1') err(400, 'bad_request', 'En-tête manquant.');
$in = $isPost ? (json_decode(file_get_contents('php://input') ?: 'null', true) ?? []) : [];

try { $p = bnb_pdo(); } catch (Throwable $e) { err(503, 'db_unavailable', 'Base MySQL injoignable : vérifiez que MySQL est démarré et le fichier config.php.'); }
bnb_upgrade($p);

/* ---------- session ---------- */
function me(): array {
  $u = $_SESSION['u'] ?? null;
  return [
    'kind' => $u['kind'] ?? null, 'name' => $u['name'] ?? '', 'role' => $u['role'] ?? '', 'login' => $u['login'] ?? '',
    'accountId' => $u['account_id'] ?? null, 'shopId' => $u['shop_id'] ?? null, 'adminId' => $u['admin_id'] ?? null,
    'agentId' => $_SESSION['agent'] ?? null,
  ];
}
function staff(): ?array { return $_SESSION['u'] ?? null; }
function is_staff(): bool { return !empty($_SESSION['u']); }

/* Ce que chacun peut lire : les codes de connexion des livreurs restent réservés aux équipes. */
function strip(string $col, array $d): array {
  if ($col === 'agents' && !is_staff()) unset($d['code']);
  return $d;
}

/* ---------- règles d'écriture ---------- */
function only_changed(?array $old, array $new, array $keys): bool {
  if (!$old) return false;
  $o = $old; $n = $new; unset($o['id'], $n['id']);
  foreach ($keys as $k) { unset($o[$k], $n[$k]); }
  ksort($o); ksort($n);
  return json_encode($o) === json_encode($n);
}
function stock_only_down(?array $old, array $new): bool {
  if (!$old) return false;
  $ov = $old['variants'] ?? []; $nv = $new['variants'] ?? [];
  if (count($ov) !== count($nv)) return false;
  foreach ($nv as $i => $v) {
    $o = $ov[$i] ?? null; if (!is_array($o) || !is_array($v)) return false;
    if ((float)($v['q'] ?? 0) > (float)($o['q'] ?? 0)) return false;
    $a = $o; $b = $v; unset($a['q'], $b['q']); ksort($a); ksort($b);
    if (json_encode($a) !== json_encode($b)) return false;
  }
  $o = $old; $n = $new; unset($o['variants'], $n['variants'], $o['id'], $n['id']); ksort($o); ksort($n);
  return json_encode($o) === json_encode($n);
}
function public_ok(PDO $p, string $col, ?array $old, ?array $new, bool $del): bool {
  if ($del || !$new) return false;
  if (!$old) {
    switch ($col) {
      case 'orders': return ($new['status'] ?? '') === 'nouvelle' && !empty($new['shopId']) && bnb_get($p, 'shops', (string)$new['shopId']);
      case 'msgs': return ($new['from'] ?? '') === 'client';
      case 'reviews': $o = bnb_get($p, 'orders', (string)($new['orderId'] ?? '')); return $o && ($o['status'] ?? '') === 'livree' && ($o['shopId'] ?? '') === ($new['shopId'] ?? '');
      case 'disputes': $o = bnb_get($p, 'orders', (string)($new['orderId'] ?? '')); return $o && ($new['status'] ?? '') === 'ouvert';
      case 'reports': return ($new['status'] ?? '') === 'ouvert';
      case 'demos': return ($new['status'] ?? 'nouvelle') === 'nouvelle';
      case 'accounts': return true;                                   // inscription « Créer ma boutique »
      case 'shops': return ($new['status'] ?? '') === 'attente';      // en attente de validation BNB
      case 'team': return ($new['role'] ?? '') === 'proprietaire';
    }
    return false;
  }
  if ($col === 'products') return stock_only_down($old, $new);          // stock décrémenté à la commande
  if ($col === 'orders') return only_changed($old, $new, ['liv']);       // attribution du livreur, réception confirmée
  if ($col === 'msgs') return only_changed($old, $new, ['readC']);
  return false;
}
function agent_ok(string $ag, string $col, string $id, ?array $old, ?array $new, bool $del): bool {
  if ($del || !$new) return false;
  if ($col === 'agents') return $id === $ag && $old && only_changed($old, $new, ['online', 'pos', 'gps', 'acc']);
  if ($col === 'orders') return $old && (($old['liv']['agentId'] ?? '') === $ag);
  if ($col === 'wallet') return !$old;                                  // règlement de la commande validée
  if ($col === 'recov') return (bool)$old;
  if ($col === 'loyalty') {                                             // points gagnés par le client à la livraison, jamais retirés
    $d = (int)($new['points'] ?? 0) - (int)($old['points'] ?? 0);
    return $d >= 0 && $d <= 100000 && $d === (int)($new['earned'] ?? 0) - (int)($old['earned'] ?? 0) && (int)($new['spent'] ?? 0) === (int)($old['spent'] ?? 0) && (!$old || ($old['acct'] ?? '') === ($new['acct'] ?? ''));
  }
  return false;
}
function owns_shop(PDO $p, array $u, ?string $sid): bool {
  if (!$sid) return false;
  if (!empty($u['shop_id']) && $u['shop_id'] === $sid) return true;
  if (empty($u['account_id'])) return false;
  $s = bnb_get($p, 'shops', $sid);
  return $s && ($s['accountId'] ?? '') === $u['account_id'];
}
/* Validation des boutiques en trois étapes : la modération, puis la finance, puis le super-admin.
   Chaque rôle ne signe que son étape, et une même personne ne peut pas signer deux étapes. */
const BNB_VSTEPS = ['mod' => 'moderation', 'fin' => 'finance', 'adm' => 'super'];
const BNB_VCHK = ['contenu' => 'mod', 'forfait' => 'fin', 'vippi' => 'fin', 'momo' => 'fin', 'revue' => 'adm'];
function same_json($a, $b): bool { return json_encode($a) === json_encode($b); }
function admin_shop_ok(array $u, ?array $old, ?array &$new, bool $del): bool {
  if ($del || !$old || !$new) return ($u['role'] ?? '') === 'super' || ($new && ($new['status'] ?? '') === 'attente');
  $role = (string)($u['role'] ?? '');
  $ov = is_array($old['val'] ?? null) ? $old['val'] : []; $nv = is_array($new['val'] ?? null) ? $new['val'] : [];
  $os = (string)($old['status'] ?? ''); $ns = (string)($new['status'] ?? '');
  if ($os === 'refusee' && $ns === 'attente') return in_array($role, ['super', 'moderation'], true) && !$nv;   // réexamen : on repart de l'étape 1
  $changed = [];
  foreach (BNB_VSTEPS as $k => $r) if (!same_json($ov[$k] ?? null, $nv[$k] ?? null)) $changed[] = $k;
  if ($changed) {
    if ($os !== 'attente' || count($changed) > 1) return false;
    $k = $changed[0];
    if (BNB_VSTEPS[$k] !== $role || isset($ov[$k]) || !is_array($nv[$k] ?? null)) return false;
    foreach (BNB_VSTEPS as $k2 => $r2) { if ($k2 === $k) break; if (empty($ov[$k2]['ok'])) return false; }
    foreach ($ov as $rec) if (is_array($rec) && (int)($rec['uid'] ?? 0) === (int)$u['id']) return false;
    if (!empty($nv[$k]['ok'])) { if ($ns !== ($k === 'adm' ? 'active' : 'attente')) return false; }
    elseif ($ns !== 'refusee') return false;
    $new['val'][$k]['uid'] = (int)$u['id'];
    $new['val'][$k]['role'] = $role;
  } elseif ($os !== $ns && ($os === 'attente' || $ns === 'attente' || ($ns === 'active' && $os !== 'suspendue'))) return false;
  if ($os === 'attente') {
    if (!same_json($old['kyc'] ?? null, $new['kyc'] ?? null) && $role !== 'moderation') return false;
    $oc = (array)($old['vchk'] ?? []); $nc = (array)($new['vchk'] ?? []);
    foreach (array_unique(array_merge(array_keys($oc), array_keys($nc))) as $c) if (($oc[$c] ?? null) !== ($nc[$c] ?? null) && (BNB_VSTEPS[BNB_VCHK[$c] ?? ''] ?? '') !== $role) return false;
  }
  return true;
}
function owner_shop_ok(?array $old, ?array $new): bool {
  if (!$new) return false;
  if (!$old) return ($new['status'] ?? '') === 'attente' && empty($new['val']) && empty($new['vchk']);
  foreach (['status', 'val', 'vchk', 'kyc', 'rejectReason', 'rejectStep'] as $f) if (!same_json($old[$f] ?? null, $new[$f] ?? null)) return false;
  return true;
}
function boost_quota_ok(PDO $p, array $new): bool {
  $s = bnb_get($p, 'shops', (string)($new['shopId'] ?? '')); if (!$s) return false;
  $acc = !empty($s['accountId']) ? bnb_get($p, 'accounts', (string)$s['accountId']) : null;
  $plans = (bnb_get($p, 'config', 'platform') ?? [])['plans'] ?? [];
  $k = (string)(($acc ? ($acc['plan'] ?? '') : ($s['plan'] ?? '')) ?: 'essentiel'); if (!isset($plans[$k])) $k = 'essentiel';
  $quota = isset($plans[$k]['boosts']) ? (int)$plans[$k]['boosts'] : (['essentiel' => 1, 'pro' => 4, 'entreprise' => 15][$k] ?? 0);
  $aid = (string)($s['accountId'] ?? ''); $sid = (string)$new['shopId'];   // bnb_get ne renvoie pas l'identifiant dans le document
  $ids = $acc ? array_column(array_filter(bnb_all($p, 'shops'), fn($x) => ($x['accountId'] ?? '') === $aid), 'id') : [$sid];
  $since = (time() - 30 * 86400) * 1000; $used = 0;
  foreach (bnb_all($p, 'boosts') as $b) if (in_array($b['shopId'] ?? '', $ids, true) && !in_array($b['status'] ?? '', ['refuse', 'annule'], true) && (int)($b['created'] ?? 0) > $since) $used++;
  return $used < $quota;
}
function staff_ok(PDO $p, array $u, string $col, string $id, ?array $old, ?array $new, bool $del): bool {
  if ($u['kind'] === 'admin') return true;
  if ($u['kind'] !== 'shop') return false;
  if (in_array($col, ['config', 'admins', 'demos'], true)) return false;
  $owned = fn($d) => (!empty($u['account_id']) && ($d['accountId'] ?? '') === $u['account_id']) || $id === ($u['shop_id'] ?? '');
  switch ($col) {
    case 'accounts': return $id === ($u['account_id'] ?? '') || (!$old && !$del);
    case 'shops': return ($old ? $owned($old) : ($new && $owned($new))) && owner_shop_ok($old, $new);
    case 'agents': foreach (array_filter([$old, $new]) as $d) if (($d['owner'] ?? '') !== 'acct' || ($d['accountId'] ?? '') !== ($u['account_id'] ?? '')) return false; return true;
    case 'audit': return !$old && !$del;
    case 'transfers':                                                  // envoyé par l'établissement d'origine, réceptionné par celui de destination (même compte)
      if ($del) return false;
      foreach (array_filter([$old, $new]) as $d) {
        $a = bnb_get($p, 'shops', (string)($d['shopId'] ?? '')); $b = bnb_get($p, 'shops', (string)($d['toShopId'] ?? ''));
        if (!$a || !$b || ($a['accountId'] ?? '') === '' || ($a['accountId'] ?? '') !== ($b['accountId'] ?? '')) return false;
        if (!owns_shop($p, $u, (string)$d['shopId']) && !owns_shop($p, $u, (string)$d['toShopId'])) return false;
      }
      return true;
    case 'loyalty':                                                    // programme de fidélité du compte
      if ($del) return false;
      foreach (array_filter([$old, $new]) as $d) { $k = (string)($d['acct'] ?? ''); if ($k === '' || !($k === ($u['account_id'] ?? '') || $k === 's_' . ($u['shop_id'] ?? ''))) return false; }
      return true;
    case 'boosts':                                                     // la boutique demande ou annule ; BNB lance, refuse, clôture
      if ($del) return false;
      if (!$old) return ($new['status'] ?? '') === 'demande' && owns_shop($p, $u, $new['shopId'] ?? null) && boost_quota_ok($p, $new);
      return ($old['status'] ?? '') === 'demande' && ($new['status'] ?? '') === 'annule' && owns_shop($p, $u, $old['shopId'] ?? null) && only_changed($old, $new, ['status', 'closedAt']);
  }
  foreach (array_filter([$old, $new]) as $d) if (!owns_shop($p, $u, $d['shopId'] ?? null)) return false;
  return true;
}
function can_write(PDO $p, string $col, string $id, ?array $old, ?array $new, bool $del): bool {
  $u = staff();
  if ($u && staff_ok($p, $u, $col, $id, $old, $new, $del)) return true;
  if (!empty($_SESSION['agent']) && agent_ok((string)$_SESSION['agent'], $col, $id, $old, $new, $del)) return true;
  return public_ok($p, $col, $old, $new, $del);
}

function login_session(array $row): void {
  session_regenerate_id(true);
  $_SESSION['u'] = ['id' => (int)$row['id'], 'kind' => $row['kind'], 'role' => $row['role'], 'name' => $row['name'], 'login' => $row['login'], 'account_id' => $row['account_id'], 'shop_id' => $row['shop_id'], 'admin_id' => $row['admin_id']];
}

/* ---------- routes ---------- */
switch ($a) {
  case 'boot': {
    $data = [];
    foreach (array_keys(BNB_COLS) as $col) { if ($col === 'config') continue; $data[$col] = array_map(fn($d) => strip($col, $d), bnb_all($p, $col)); }
    out(['seq' => bnb_seq($p), 'me' => me(), 'config' => bnb_get($p, 'config', 'platform'), 'data' => $data]);
  }
  case 'changes': {
    $since = max(0, (int)($_GET['since'] ?? 0));
    $min = (int)$p->query('SELECT COALESCE(MIN(seq),0) FROM ' . bnb_t('changes'))->fetchColumn();
    if ($since > 0 && $min > $since + 1) out(['reset' => true, 'me' => me()]);
    $st = $p->prepare('SELECT seq, col, doc_id, op FROM ' . bnb_t('changes') . ' WHERE seq > ? ORDER BY seq LIMIT 3000');
    $st->execute([$since]);
    $last = $since; $by = [];
    foreach ($st as $r) { $last = (int)$r['seq']; $by[$r['col'] . '/' . $r['doc_id']] = $r; }
    $ch = [];
    foreach ($by as $r) {
      if (!bnb_valid_col($r['col'])) continue;
      $d = $r['op'] === 's' ? bnb_get($p, $r['col'], $r['doc_id']) : null;
      $ch[] = $d === null ? ['col' => $r['col'], 'id' => $r['doc_id'], 'op' => 'd'] : ['col' => $r['col'], 'id' => $r['doc_id'], 'op' => 's', 'data' => $r['col'] === 'config' ? $d : strip($r['col'], $d)];
    }
    out(['seq' => $last, 'changes' => $ch, 'me' => me()]);
  }
  case 'set':
  case 'del': {
    if (!$isPost) err(405, 'method');
    $col = (string)($in['col'] ?? ''); $id = (string)($in['id'] ?? '');
    if (!bnb_valid_col($col) || !bnb_valid_id($id)) err(400, 'invalid-argument', 'Collection ou identifiant invalide.');
    $del = $a === 'del';
    $new = $del ? null : ($in['data'] ?? null);
    if (!$del && !is_array($new)) err(400, 'invalid-argument', 'Document invalide.');
    if (!$del && strlen(json_encode($new)) > 4_000_000) err(413, 'too-large', 'Document trop volumineux.');
    $p->beginTransaction();
    try {
      $old = bnb_get($p, $col, $id);
      if ($col === 'agents' && $old && !$del && !is_staff() && !isset($new['code'])) $new['code'] = $old['code'] ?? null;   // le code n'est jamais envoyé aux non-équipes
      $su = staff();
      if ($col === 'shops' && $su && $su['kind'] === 'admin' && !admin_shop_ok($su, $old, $new, $del)) { $p->rollBack(); err(403, 'permission-denied', 'Validation refusée : chaque étape est signée par son rôle (modération, puis finance, puis super-admin), et par trois personnes différentes.'); }
      if (!can_write($p, $col, $id, $old, $new, $del)) { $p->rollBack(); err(403, 'permission-denied', 'Action non autorisée pour ce compte.'); }
      $seq = $del ? bnb_delete($p, $col, $id) : bnb_put($p, $col, $id, $new);
      $u = staff();
      if ($u && $u['kind'] === 'shop' && $col === 'shops' && empty($u['account_id']) && !empty($new['accountId']) && $id === ($u['shop_id'] ?? '')) {
        $p->prepare('UPDATE ' . bnb_t('users') . ' SET account_id=? WHERE id=?')->execute([$new['accountId'], $u['id']]);
        $_SESSION['u']['account_id'] = $new['accountId'];
      }
      $p->commit();
    } catch (Throwable $e) { if ($p->inTransaction()) $p->rollBack(); throw $e; }
    if (random_int(1, 200) === 1) $p->prepare('DELETE FROM ' . bnb_t('changes') . ' WHERE at < ?')->execute([(new DateTime('-3 days'))->format('Y-m-d H:i:s')]);
    $doc = $del ? null : ($col === 'config' ? $new : strip($col, $new));
    if ($doc !== null) $doc['id'] = $id;
    out(['ok' => true, 'seq' => $seq, 'doc' => $doc]);
  }
  case 'me': out(['me' => me()]);
  case 'login': {
    if (!$isPost) err(405, 'method');
    $key = bnb_login_key((string)($in['login'] ?? ''));
    $st = $p->prepare('SELECT * FROM ' . bnb_t('users') . ' WHERE login=? AND active=1');
    $st->execute([$key]);
    $row = $st->fetch();
    $space = (string)($in['space'] ?? '');
    if (!$row || !password_verify((string)($in['password'] ?? ''), $row['pass_hash'])) { usleep(700000); err(401, 'bad_credentials', 'Identifiant ou mot de passe incorrect.'); }
    if ($space === 'console' && $row['kind'] !== 'admin') err(403, 'wrong_space', 'Ce compte n’a pas accès à la Console BNB.');
    login_session($row);
    $p->prepare('UPDATE ' . bnb_t('users') . ' SET last_login=? WHERE id=?')->execute([date('Y-m-d H:i:s'), $row['id']]);
    out(['me' => me()]);
  }
  case 'logout': { unset($_SESSION['u']); out(['me' => me()]); }
  case 'agent_login': {
    if (!$isPost) err(405, 'method');
    $ag = bnb_get($p, 'agents', (string)($in['agentId'] ?? ''));
    if (!$ag || ($ag['status'] ?? '') === 'suspendu') err(403, 'agent_refused', 'Compte livreur introuvable ou suspendu.');
    if (!hash_equals((string)($ag['code'] ?? ''), (string)($in['code'] ?? ''))) { usleep(700000); err(401, 'bad_code', 'Code incorrect.'); }
    $_SESSION['agent'] = (string)$in['agentId'];
    out(['me' => me()]);
  }
  case 'agent_pos': {                                                     // position GPS envoyée par l'application Android LivBNB
    if (!$isPost) err(405, 'method');
    $ag = (string)($_SESSION['agent'] ?? ''); if ($ag === '') err(401, 'login_required', 'Connectez-vous à LivBNB.');
    $lat = (float)($in['lat'] ?? 0); $lng = (float)($in['lng'] ?? 0); $acc = (float)($in['acc'] ?? 0);
    if (abs($lat) > 90 || abs($lng) > 180 || ($lat == 0.0 && $lng == 0.0)) err(400, 'invalid-argument', 'Position invalide.');
    $p->beginTransaction();
    try {
      $d = bnb_get($p, 'agents', $ag);
      if (!$d || ($d['status'] ?? '') === 'suspendu') { $p->rollBack(); err(403, 'agent_refused', 'Compte livreur introuvable ou suspendu.'); }
      $d['pos'] = ['lat' => round($lat, 6), 'lng' => round($lng, 6)];
      $d['gps'] = (int)round(microtime(true) * 1000);
      $d['acc'] = $acc > 0 ? (int)round(min($acc, 99999)) : null;
      $seq = bnb_put($p, 'agents', $ag, $d);
      $p->commit();
    } catch (Throwable $e) { if ($p->inTransaction()) $p->rollBack(); throw $e; }
    out(['ok' => true, 'seq' => $seq, 'online' => !empty($d['online'])]);
  }
  case 'agent_logout': { unset($_SESSION['agent']); out(['me' => me()]); }
  case 'register': {
    if (!$isPost) err(405, 'method');
    $acc = bnb_get($p, 'accounts', (string)($in['accountId'] ?? ''));
    $shop = bnb_get($p, 'shops', (string)($in['shopId'] ?? ''));
    $pw = (string)($in['password'] ?? ''); $key = bnb_login_key((string)($in['login'] ?? ''));
    if (!$acc || !$shop || ($shop['accountId'] ?? '') !== $in['accountId']) err(400, 'invalid-argument', 'Boutique introuvable.');
    if (((int)($acc['created'] ?? 0)) < (time() - 7200) * 1000) err(403, 'too_late', 'Inscription expirée : contactez BNB.');
    if (strlen($pw) < 8) err(400, 'weak_password', 'Le mot de passe doit contenir au moins 8 caractères.');
    if (strlen($key) < 6) err(400, 'bad_login', 'Téléphone ou e-mail invalide.');
    $st = $p->prepare('SELECT COUNT(*) FROM ' . bnb_t('users') . ' WHERE account_id=? OR login=?');
    $st->execute([$in['accountId'], $key]);
    if ((int)$st->fetchColumn() > 0) err(409, 'exists', 'Ce numéro ou ce compte a déjà un accès. Connectez-vous.');
    $uid = bnb_user_create($p, ['login' => $key, 'name' => (string)($acc['owner'] ?? $acc['name'] ?? 'Propriétaire'), 'password' => $pw, 'kind' => 'shop', 'role' => 'proprietaire', 'account_id' => $in['accountId']]);
    $st = $p->prepare('SELECT * FROM ' . bnb_t('users') . ' WHERE id=?'); $st->execute([$uid]);
    login_session($st->fetch());
    out(['me' => me()]);
  }
  case 'passwd': {
    if (!$isPost) err(405, 'method');
    $u = staff(); if (!$u) err(401, 'login_required', 'Connectez-vous.');
    $st = $p->prepare('SELECT pass_hash FROM ' . bnb_t('users') . ' WHERE id=?'); $st->execute([$u['id']]);
    if (!password_verify((string)($in['old'] ?? ''), (string)$st->fetchColumn())) err(401, 'bad_credentials', 'Mot de passe actuel incorrect.');
    if (strlen((string)($in['new'] ?? '')) < 8) err(400, 'weak_password', 'Le nouveau mot de passe doit contenir au moins 8 caractères.');
    $p->prepare('UPDATE ' . bnb_t('users') . ' SET pass_hash=? WHERE id=?')->execute([password_hash((string)$in['new'], PASSWORD_DEFAULT), $u['id']]);
    out(['ok' => true]);
  }
  case 'staff_create': {                                                   // le super-admin ouvre l'accès Console d'un membre de l'équipe
    if (!$isPost) err(405, 'method');
    $u = staff(); if (!$u || $u['kind'] !== 'admin' || $u['role'] !== 'super') err(403, 'permission-denied', 'Seul le super-admin crée les accès à la Console.');
    $ad = bnb_get($p, 'admins', (string)($in['adminId'] ?? '')); if (!$ad) err(400, 'invalid-argument', 'Membre introuvable.');
    $key = bnb_login_key((string)($in['login'] ?? '')); $pw = (string)($in['password'] ?? '');
    if (strlen($key) < 6) err(400, 'bad_login', 'Téléphone ou e-mail invalide.');
    if (strlen($pw) < 8) err(400, 'weak_password', 'Le mot de passe provisoire doit contenir au moins 8 caractères.');
    $st = $p->prepare('SELECT COUNT(*) FROM ' . bnb_t('users') . ' WHERE login=?'); $st->execute([$key]);
    if ((int)$st->fetchColumn() > 0) err(409, 'exists', 'Ce téléphone a déjà un accès.');
    bnb_user_create($p, ['login' => $key, 'name' => (string)($ad['name'] ?? 'Équipe BNB'), 'password' => $pw, 'kind' => 'admin', 'role' => (string)($ad['role'] ?? 'support'), 'admin_id' => (string)$in['adminId']]);
    out(['ok' => true, 'login' => $key]);
  }
  case 'staff_disable': {
    if (!$isPost) err(405, 'method');
    $u = staff(); if (!$u || $u['kind'] !== 'admin' || $u['role'] !== 'super') err(403, 'permission-denied', 'Seul le super-admin retire les accès à la Console.');
    $aid = (string)($in['adminId'] ?? ''); if ($aid === '' || $aid === (string)($u['admin_id'] ?? '')) err(400, 'invalid-argument', 'Vous ne pouvez pas retirer votre propre accès.');
    $p->prepare('UPDATE ' . bnb_t('users') . ' SET active=0 WHERE kind=? AND admin_id=?')->execute(['admin', $aid]);
    out(['ok' => true]);
  }
  case 'upload': {
    if (!$isPost) err(405, 'method');
    $u = staff(); if (!$u) err(401, 'login_required', 'Connectez-vous à votre espace boutique pour envoyer des photos.');
    $sid = (string)($_POST['shopId'] ?? '');
    if (!bnb_valid_id($sid) || !bnb_get($p, 'shops', $sid)) err(400, 'invalid-argument', 'Boutique introuvable.');
    if ($u['kind'] !== 'admin' && !owns_shop($p, $u, $sid)) err(403, 'permission-denied', 'Vous ne pouvez envoyer des photos que pour vos établissements.');
    $f = $_FILES['file'] ?? null;
    if (!$f || ($f['error'] ?? 1) !== UPLOAD_ERR_OK) err(400, 'upload_failed', ($f['error'] ?? 0) === UPLOAD_ERR_INI_SIZE ? 'Photo trop lourde pour le serveur (upload_max_filesize).' : 'Envoi de la photo impossible.');
    if ($f['size'] > 8 * 1024 * 1024) err(413, 'too-large', 'Photo trop lourde (8 Mo au plus).');
    $info = @getimagesize($f['tmp_name']);
    $ext = ['image/jpeg' => 'jpg', 'image/png' => 'png', 'image/webp' => 'webp'][$info['mime'] ?? ''] ?? null;
    if (!$ext) err(415, 'bad_type', 'Format non pris en charge : choisissez une image JPG, PNG ou WebP.');
    $dir = bnb_root() . '/uploads/' . $sid;
    if (!is_dir($dir) && !@mkdir($dir, 0775, true)) err(500, 'server', 'Impossible de créer le dossier uploads : vérifiez les droits d’écriture.');
    $name = bin2hex(random_bytes(8)) . '.' . $ext;
    if (!move_uploaded_file($f['tmp_name'], $dir . '/' . $name)) err(500, 'server', 'Impossible d’enregistrer la photo.');
    out(['id' => $sid . '/' . $name, 'url' => 'uploads/' . $sid . '/' . $name]);
  }
  default: err(404, 'unknown', 'Action inconnue.');
}
