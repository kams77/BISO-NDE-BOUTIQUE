<?php
/* Boutique nde Biso : couche de données MySQL (et SQLite pour les tests automatiques). */
declare(strict_types=1);

const BNB_PREFIX = 'bnb_';
const BNB_SCHEMA_VERSION = '3';   /* à augmenter quand une table ou une vue change : l'API met la base à jour toute seule */

/* Collections de l'application : colonnes indexées extraites du document JSON.
   [colonne SQL => [chemin dans le document, type SQL]] */
const BNB_COLS = [
  'config'    => [],
  'accounts'  => ['name' => ['name', 'VARCHAR(160)'], 'owner' => ['owner', 'VARCHAR(160)'], 'phone' => ['phone', 'VARCHAR(40)'], 'plan' => ['plan', 'VARCHAR(20)'], 'paid_until' => ['paidUntil', 'BIGINT'], 'created' => ['created', 'BIGINT']],
  'shops'     => ['account_id' => ['accountId', 'VARCHAR(64)'], 'name' => ['name', 'VARCHAR(160)'], 'type' => ['type', 'VARCHAR(30)'], 'commune' => ['commune', 'VARCHAR(60)'], 'phone' => ['phone', 'VARCHAR(40)'], 'status' => ['status', 'VARCHAR(20)'], 'created' => ['created', 'BIGINT']],
  'products'  => ['shop_id' => ['shopId', 'VARCHAR(64)'], 'name' => ['name', 'VARCHAR(200)'], 'ref' => ['ref', 'VARCHAR(60)'], 'kind' => ['kind', 'VARCHAR(30)'], 'cat' => ['cat', 'VARCHAR(30)'], 'price' => ['price', 'DECIMAL(12,2)'], 'published' => ['published', 'TINYINT'], 'created' => ['created', 'BIGINT']],
  'orders'    => ['shop_id' => ['shopId', 'VARCHAR(64)'], 'num' => ['num', 'VARCHAR(30)'], 'status' => ['status', 'VARCHAR(20)'], 'pay' => ['pay', 'VARCHAR(20)'], 'total' => ['total', 'DECIMAL(12,2)'], 'paid' => ['paid', 'TINYINT'], 'customer_name' => ['customer.name', 'VARCHAR(160)'], 'customer_phone' => ['customer.phone', 'VARCHAR(40)'], 'customer_commune' => ['customer.commune', 'VARCHAR(60)'], 'liv_status' => ['liv.st', 'VARCHAR(20)'], 'agent_id' => ['liv.agentId', 'VARCHAR(64)'], 'created' => ['created', 'BIGINT']],
  'sales'     => ['shop_id' => ['shopId', 'VARCHAR(64)'], 'total' => ['total', 'DECIMAL(12,2)'], 'pay' => ['pay', 'VARCHAR(20)'], 'created' => ['created', 'BIGINT']],
  'wallet'    => ['shop_id' => ['shopId', 'VARCHAR(64)'], 'type' => ['type', 'VARCHAR(30)'], 'amount' => ['amount', 'DECIMAL(12,2)'], 'ref' => ['ref', 'VARCHAR(80)'], 'created' => ['created', 'BIGINT']],
  'team'      => ['shop_id' => ['shopId', 'VARCHAR(64)'], 'name' => ['name', 'VARCHAR(160)'], 'role' => ['role', 'VARCHAR(30)'], 'phone' => ['phone', 'VARCHAR(40)']],
  'boosts'    => ['shop_id' => ['shopId', 'VARCHAR(64)'], 'target' => ['target', 'VARCHAR(10)'], 'product_id' => ['pid', 'VARCHAR(64)'], 'status' => ['status', 'VARCHAR(20)'], 'price' => ['price', 'DECIMAL(12,2)'], 'start_at' => ['start', 'BIGINT'], 'end_at' => ['end', 'BIGINT'], 'created' => ['created', 'BIGINT']],
  'agents'    => ['name' => ['name', 'VARCHAR(160)'], 'phone' => ['phone', 'VARCHAR(40)'], 'owner' => ['owner', 'VARCHAR(10)'], 'account_id' => ['accountId', 'VARCHAR(64)'], 'commune' => ['commune', 'VARCHAR(60)'], 'status' => ['status', 'VARCHAR(20)'], 'online' => ['online', 'TINYINT'], 'created' => ['created', 'BIGINT']],
  'msgs'      => ['shop_id' => ['shopId', 'VARCHAR(64)'], 'thread' => ['thread', 'VARCHAR(100)'], 'sender' => ['from', 'VARCHAR(10)'], 'created' => ['created', 'BIGINT']],
  'reviews'   => ['shop_id' => ['shopId', 'VARCHAR(64)'], 'order_id' => ['orderId', 'VARCHAR(64)'], 'stars' => ['stars', 'TINYINT'], 'created' => ['created', 'BIGINT']],
  'reports'   => ['shop_id' => ['shopId', 'VARCHAR(64)'], 'product_id' => ['pid', 'VARCHAR(64)'], 'status' => ['status', 'VARCHAR(20)'], 'created' => ['created', 'BIGINT']],
  'disputes'  => ['shop_id' => ['shopId', 'VARCHAR(64)'], 'order_id' => ['orderId', 'VARCHAR(64)'], 'status' => ['status', 'VARCHAR(20)'], 'created' => ['created', 'BIGINT']],
  'recov'     => ['shop_id' => ['shopId', 'VARCHAR(64)'], 'order_id' => ['orderId', 'VARCHAR(64)'], 'status' => ['status', 'VARCHAR(20)'], 'created' => ['created', 'BIGINT']],
  'measures'  => ['shop_id' => ['shopId', 'VARCHAR(64)'], 'status' => ['status', 'VARCHAR(20)'], 'created' => ['created', 'BIGINT']],
  'suppliers' => ['shop_id' => ['shopId', 'VARCHAR(64)'], 'name' => ['name', 'VARCHAR(160)']],
  'achats'    => ['shop_id' => ['shopId', 'VARCHAR(64)'], 'num' => ['num', 'VARCHAR(30)'], 'status' => ['status', 'VARCHAR(20)'], 'total' => ['total', 'DECIMAL(12,2)'], 'created' => ['created', 'BIGINT']],
  'devis'     => ['shop_id' => ['shopId', 'VARCHAR(64)'], 'num' => ['num', 'VARCHAR(30)'], 'status' => ['status', 'VARCHAR(20)'], 'total' => ['total', 'DECIMAL(12,2)'], 'created' => ['created', 'BIGINT']],
  'demos'     => ['name' => ['name', 'VARCHAR(160)'], 'phone' => ['phone', 'VARCHAR(40)'], 'status' => ['status', 'VARCHAR(20)'], 'created' => ['created', 'BIGINT']],
  'audit'     => ['action' => ['action', 'VARCHAR(120)'], 'role' => ['role', 'VARCHAR(20)'], 't' => ['t', 'BIGINT']],
  'admins'    => ['name' => ['name', 'VARCHAR(160)'], 'role' => ['role', 'VARCHAR(20)'], 'phone' => ['phone', 'VARCHAR(40)']],
  'transfers' => ['account_id' => ['accountId', 'VARCHAR(64)'], 'shop_id' => ['shopId', 'VARCHAR(64)'], 'to_shop_id' => ['toShopId', 'VARCHAR(64)'], 'num' => ['num', 'VARCHAR(30)'], 'status' => ['status', 'VARCHAR(20)'], 'created' => ['created', 'BIGINT'], 'received_at' => ['receivedAt', 'BIGINT']],
  'loyalty'   => ['acct' => ['acct', 'VARCHAR(64)'], 'phone' => ['phone', 'VARCHAR(40)'], 'name' => ['name', 'VARCHAR(160)'], 'points' => ['points', 'INT'], 'visits' => ['visits', 'INT'], 'created' => ['created', 'BIGINT'], 'last_at' => ['t', 'BIGINT']],
];

function bnb_root(): string { return dirname(__DIR__); }

function bnb_config(): ?array {
  $f = bnb_root() . '/config.php';
  if (!is_file($f)) return null;
  $c = require $f;
  return is_array($c) ? $c : null;
}

function bnb_pdo(?array $given = null): PDO {
  static $pdo = null;
  if ($given === null && $pdo) return $pdo;
  $cfg = $given ?? bnb_config();
  if (!$cfg) throw new RuntimeException('not_installed');
  if (!empty($cfg['dsn'])) {
    $p = new PDO($cfg['dsn'], $cfg['user'] ?? null, $cfg['pass'] ?? null);
  } else {
    $dsn = sprintf('mysql:host=%s;port=%d;dbname=%s;charset=utf8mb4', $cfg['host'] ?? '127.0.0.1', (int)($cfg['port'] ?? 3306), $cfg['name']);
    $p = new PDO($dsn, $cfg['user'] ?? 'root', $cfg['pass'] ?? '', [PDO::MYSQL_ATTR_INIT_COMMAND => "SET NAMES utf8mb4"]);
  }
  $p->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
  $p->setAttribute(PDO::ATTR_DEFAULT_FETCH_MODE, PDO::FETCH_ASSOC);
  if ($p->getAttribute(PDO::ATTR_DRIVER_NAME) === 'sqlite') $p->exec('PRAGMA journal_mode=WAL');
  if ($given === null) $pdo = $p;
  return $p;
}

function bnb_driver(PDO $p): string { return $p->getAttribute(PDO::ATTR_DRIVER_NAME); }
function bnb_t(string $col): string { return BNB_PREFIX . $col; }
function bnb_now(): string { return (new DateTime())->format('Y-m-d H:i:s.v'); }

/* Schéma : généré à partir de BNB_COLS pour MySQL/MariaDB (et SQLite pour les tests). */
function bnb_schema(string $driver = 'mysql'): array {
  $my = $driver === 'mysql';
  $tail = $my ? ' ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci' : '';
  $json = $my ? 'JSON' : 'TEXT';
  $sql = [];
  foreach (BNB_COLS as $col => $cols) {
    $t = bnb_t($col);
    $lines = ["  id VARCHAR(64) NOT NULL PRIMARY KEY"];
    foreach ($cols as $c => [$path, $type]) $lines[] = "  $c " . ($my ? $type : (str_starts_with($type, 'VARCHAR') ? 'TEXT' : (str_starts_with($type, 'DECIMAL') ? 'REAL' : 'INTEGER'))) . " NULL";
    $lines[] = "  data $json NOT NULL";
    $lines[] = "  version INT NOT NULL DEFAULT 1";
    $lines[] = "  updated_at " . ($my ? 'DATETIME(3)' : 'TEXT') . " NULL";
    $idx = array_values(array_filter(array_keys($cols), fn($c) => in_array($c, ['shop_id', 'account_id', 'status', 'created', 'num', 'customer_phone', 'agent_id', 'thread', 'order_id', 't', 'to_shop_id', 'acct', 'phone'], true)));
    if ($my) foreach ($idx as $c) $lines[] = "  INDEX idx_{$col}_{$c} ($c)";
    $sql[] = "CREATE TABLE IF NOT EXISTS $t (\n" . implode(",\n", $lines) . "\n)$tail";
    if (!$my) foreach ($idx as $c) $sql[] = "CREATE INDEX IF NOT EXISTS idx_{$col}_{$c} ON $t ($c)";
  }
  $sql[] = "CREATE TABLE IF NOT EXISTS " . bnb_t('changes') . " (\n  seq " . ($my ? 'BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY' : 'INTEGER PRIMARY KEY AUTOINCREMENT') . ",\n  col VARCHAR(32) NOT NULL,\n  doc_id VARCHAR(64) NOT NULL,\n  op CHAR(1) NOT NULL,\n  at " . ($my ? 'DATETIME(3)' : 'TEXT') . " NOT NULL\n)$tail";
  $sql[] = "CREATE TABLE IF NOT EXISTS " . bnb_t('users') . " (\n  id " . ($my ? 'INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY' : 'INTEGER PRIMARY KEY AUTOINCREMENT') . ",\n  login VARCHAR(120) NOT NULL UNIQUE,\n  name VARCHAR(160) NOT NULL,\n  pass_hash VARCHAR(255) NOT NULL,\n  kind VARCHAR(10) NOT NULL,\n  role VARCHAR(30) NOT NULL,\n  account_id VARCHAR(64) NULL,\n  shop_id VARCHAR(64) NULL,\n  admin_id VARCHAR(64) NULL,\n  active TINYINT NOT NULL DEFAULT 1,\n  created_at " . ($my ? 'DATETIME' : 'TEXT') . " NOT NULL,\n  last_login " . ($my ? 'DATETIME' : 'TEXT') . " NULL" . ($my ? ",\n  INDEX idx_users_account (account_id)" : '') . "\n)$tail";
  if (!$my) $sql[] = "CREATE INDEX IF NOT EXISTS idx_users_account ON " . bnb_t('users') . " (account_id)";
  if ($my) {
    $p = BNB_PREFIX;
    $sql[] = "CREATE OR REPLACE VIEW {$p}v_commandes AS SELECT o.id, o.num, s.name AS boutique, o.status AS statut, o.pay AS paiement, o.total, o.paid AS paye, o.customer_name AS client, o.customer_phone AS telephone, o.customer_commune AS commune, o.liv_status AS livraison, a.name AS livreur, FROM_UNIXTIME(o.created/1000) AS cree_le FROM {$p}orders o LEFT JOIN {$p}shops s ON s.id=o.shop_id LEFT JOIN {$p}agents a ON a.id=o.agent_id";
    $sql[] = "CREATE OR REPLACE VIEW {$p}v_ventes_par_jour AS SELECT DATE(FROM_UNIXTIME(o.created/1000)) AS jour, s.name AS boutique, COUNT(*) AS commandes, SUM(o.total) AS montant FROM {$p}orders o LEFT JOIN {$p}shops s ON s.id=o.shop_id WHERE o.status='livree' GROUP BY DATE(FROM_UNIXTIME(o.created/1000)), s.name";
    $sql[] = "CREATE OR REPLACE VIEW {$p}v_caisse_par_jour AS SELECT DATE(FROM_UNIXTIME(v.created/1000)) AS jour, s.name AS boutique, COUNT(*) AS tickets, SUM(v.total) AS montant FROM {$p}sales v LEFT JOIN {$p}shops s ON s.id=v.shop_id GROUP BY DATE(FROM_UNIXTIME(v.created/1000)), s.name";
    $sql[] = "CREATE OR REPLACE VIEW {$p}v_soldes AS SELECT s.id AS shop_id, s.name AS boutique, COALESCE(SUM(w.amount),0) AS solde FROM {$p}shops s LEFT JOIN {$p}wallet w ON w.shop_id=s.id GROUP BY s.id, s.name";
    $sql[] = "CREATE OR REPLACE VIEW {$p}v_boosts AS SELECT b.id, s.name AS boutique, b.target AS cible, pr.name AS article, b.status AS statut, FROM_UNIXTIME(b.start_at/1000) AS debut, FROM_UNIXTIME(b.end_at/1000) AS fin, FROM_UNIXTIME(b.created/1000) AS demande_le FROM {$p}boosts b LEFT JOIN {$p}shops s ON s.id=b.shop_id LEFT JOIN {$p}products pr ON pr.id=b.product_id";
    $sql[] = "CREATE OR REPLACE VIEW {$p}v_transferts AS SELECT t.num, f.name AS depuis, d.name AS vers, t.status AS statut, JSON_LENGTH(t.data, '$.lines') AS lignes, FROM_UNIXTIME(t.created/1000) AS envoye_le, FROM_UNIXTIME(t.received_at/1000) AS recu_le FROM {$p}transfers t LEFT JOIN {$p}shops f ON f.id=t.shop_id LEFT JOIN {$p}shops d ON d.id=t.to_shop_id";
    $sql[] = "CREATE OR REPLACE VIEW {$p}v_fidelite AS SELECT COALESCE(c.name, l.acct) AS compte, l.name AS client, l.phone AS telephone, l.points, l.visits AS visites, FROM_UNIXTIME(l.last_at/1000) AS dernier_passage FROM {$p}loyalty l LEFT JOIN {$p}accounts c ON c.id=l.acct";
    $sql[] = "CREATE OR REPLACE VIEW {$p}v_validations AS SELECT s.name AS boutique, s.type, s.status AS statut, JSON_UNQUOTE(JSON_EXTRACT(s.data, '$.val.mod.by')) AS moderation, JSON_UNQUOTE(JSON_EXTRACT(s.data, '$.val.fin.by')) AS finance, JSON_UNQUOTE(JSON_EXTRACT(s.data, '$.val.adm.by')) AS administration, JSON_UNQUOTE(JSON_EXTRACT(s.data, '$.rejectReason')) AS motif_refus, FROM_UNIXTIME(s.created/1000) AS inscrite_le FROM {$p}shops s WHERE s.status IN ('attente','refusee') OR JSON_EXTRACT(s.data, '$.val') IS NOT NULL";
    $sql[] = "CREATE OR REPLACE VIEW {$p}v_livraisons AS SELECT o.num, s.name AS boutique, o.customer_commune AS commune_client, o.liv_status AS etat, a.name AS livreur, a.phone AS tel_livreur, FROM_UNIXTIME(o.created/1000) AS cree_le FROM {$p}orders o LEFT JOIN {$p}shops s ON s.id=o.shop_id LEFT JOIN {$p}agents a ON a.id=o.agent_id WHERE o.liv_status IS NOT NULL";
  }
  return $sql;
}

function bnb_pick(array $doc, string $path) {
  $v = $doc;
  foreach (explode('.', $path) as $k) { if (!is_array($v) || !array_key_exists($k, $v)) return null; $v = $v[$k]; }
  if (is_bool($v)) return $v ? 1 : 0;
  if (is_array($v)) return json_encode($v, JSON_UNESCAPED_UNICODE);
  return $v;
}

function bnb_valid_col(string $col): bool { return array_key_exists($col, BNB_COLS); }
function bnb_valid_id(string $id): bool { return (bool)preg_match('/^[A-Za-z0-9_~.\-]{1,64}$/', $id); }

function bnb_get(PDO $p, string $col, string $id): ?array {
  $st = $p->prepare('SELECT data FROM ' . bnb_t($col) . ' WHERE id=?');
  $st->execute([$id]);
  $r = $st->fetch();
  return $r ? json_decode($r['data'], true) : null;
}

function bnb_all(PDO $p, string $col): array {
  $out = [];
  foreach ($p->query('SELECT id, data FROM ' . bnb_t($col)) as $r) { $d = json_decode($r['data'], true) ?: []; $d['id'] = $r['id']; $out[] = $d; }
  return $out;
}

function bnb_log(PDO $p, string $col, string $id, string $op): int {
  $p->prepare('INSERT INTO ' . bnb_t('changes') . ' (col, doc_id, op, at) VALUES (?,?,?,?)')->execute([$col, $id, $op, bnb_now()]);
  return (int)$p->lastInsertId();
}

/* Écrit le document entier (remplace l'ancien), met à jour les colonnes indexées et le journal. */
function bnb_put(PDO $p, string $col, string $id, array $data): int {
  unset($data['id']);
  $cols = BNB_COLS[$col];
  $vals = [];
  foreach ($cols as $c => [$path, $type]) {
    $v = bnb_pick($data, $path);
    if ($v !== null && !str_starts_with($type, 'VARCHAR')) $v = is_numeric($v) ? $v + 0 : null;
    elseif ($v !== null && preg_match('/VARCHAR\((\d+)\)/', $type, $m)) $v = mb_substr((string)$v, 0, (int)$m[1]);
    $vals[$c] = $v;
  }
  $json = json_encode($data, JSON_UNESCAPED_UNICODE | JSON_PRESERVE_ZERO_FRACTION);
  $t = bnb_t($col);
  $lock = bnb_driver($p) === 'mysql' ? ' FOR UPDATE' : '';
  $st = $p->prepare("SELECT version FROM $t WHERE id=?$lock");
  $st->execute([$id]);
  $old = $st->fetch();
  if ($old) {
    $set = implode('', array_map(fn($c) => "$c=?, ", array_keys($vals)));
    $p->prepare("UPDATE $t SET {$set}data=?, version=version+1, updated_at=? WHERE id=?")->execute([...array_values($vals), $json, bnb_now(), $id]);
  } else {
    $names = implode(', ', array_merge(['id'], array_keys($vals), ['data', 'version', 'updated_at']));
    $q = implode(',', array_fill(0, count($vals) + 4, '?'));
    $p->prepare("INSERT INTO $t ($names) VALUES ($q)")->execute([$id, ...array_values($vals), $json, 1, bnb_now()]);
  }
  return bnb_log($p, $col, $id, 's');
}

function bnb_delete(PDO $p, string $col, string $id): int {
  $p->prepare('DELETE FROM ' . bnb_t($col) . ' WHERE id=?')->execute([$id]);
  return bnb_log($p, $col, $id, 'd');
}

function bnb_seq(PDO $p): int { return (int)$p->query('SELECT COALESCE(MAX(seq),0) FROM ' . bnb_t('changes'))->fetchColumn(); }

/* Identifiants de connexion : téléphone (chiffres, indicatif 243) ou e-mail. */
function bnb_login_key(string $s): string {
  $s = trim(mb_strtolower($s));
  if (str_contains($s, '@')) return $s;
  $d = preg_replace('/\D+/', '', $s);
  if (strlen($d) === 10 && $d[0] === '0') $d = '243' . substr($d, 1);
  if (strlen($d) === 9) $d = '243' . $d;
  return $d;
}

function bnb_user_create(PDO $p, array $u): int {
  $p->prepare('INSERT INTO ' . bnb_t('users') . ' (login, name, pass_hash, kind, role, account_id, shop_id, admin_id, active, created_at) VALUES (?,?,?,?,?,?,?,?,1,?)')
    ->execute([bnb_login_key($u['login']), $u['name'], password_hash($u['password'], PASSWORD_DEFAULT), $u['kind'], $u['role'], $u['account_id'] ?? null, $u['shop_id'] ?? null, $u['admin_id'] ?? null, date('Y-m-d H:i:s')]);
  return (int)$p->lastInsertId();
}

/* Décale les dates des données de démonstration pour qu'elles soient récentes. */
function bnb_shift_doc(array $o, int $sh): array {
  foreach (['created', 'paidUntil', 'due', 't', 'closedAt', 'receivedAt', 'validUntil', 'replyAt', 'updated', 'start', 'end'] as $k) if (isset($o[$k]) && is_numeric($o[$k])) $o[$k] += $sh;
  if (!empty($o['hist']) && is_array($o['hist'])) foreach ($o['hist'] as &$h) if (isset($h['t'])) $h['t'] += $sh;
  unset($h);
  if (!empty($o['liv']) && is_array($o['liv'])) {
    foreach (['offeredAt', 'acceptedAt', 'takenAt', 'rcvAt', 'validatedAt'] as $k) if (isset($o['liv'][$k]) && is_numeric($o['liv'][$k])) $o['liv'][$k] += $sh;
    if (!empty($o['liv']['log'])) foreach ($o['liv']['log'] as &$h) if (isset($h['t'])) $h['t'] += $sh;
    unset($h);
  }
  return $o;
}

/* Met à jour une base déjà installée (nouvelles tables, nouvelles vues) une seule fois par version du schéma. */
function bnb_upgrade(PDO $p): void {
  $mark = bnb_root() . '/schema.version';
  if (is_file($mark) && trim((string)@file_get_contents($mark)) === BNB_SCHEMA_VERSION) return;
  foreach (bnb_schema(bnb_driver($p)) as $q) { try { $p->exec($q); } catch (Throwable $e) { error_log('[BNB schéma] ' . $e->getMessage()); } }
  @file_put_contents($mark, BNB_SCHEMA_VERSION);
}
