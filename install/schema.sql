-- Boutique nde Biso : schéma MySQL / MariaDB (généré par api/lib.php)
-- L’installateur (install/) crée ces tables automatiquement.

CREATE TABLE IF NOT EXISTS bnb_config (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_accounts (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  name VARCHAR(160) NULL,
  owner VARCHAR(160) NULL,
  phone VARCHAR(40) NULL,
  plan VARCHAR(20) NULL,
  paid_until BIGINT NULL,
  created BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_accounts_phone (phone),
  INDEX idx_accounts_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_shops (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  account_id VARCHAR(64) NULL,
  name VARCHAR(160) NULL,
  type VARCHAR(30) NULL,
  commune VARCHAR(60) NULL,
  phone VARCHAR(40) NULL,
  status VARCHAR(20) NULL,
  created BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_shops_account_id (account_id),
  INDEX idx_shops_phone (phone),
  INDEX idx_shops_status (status),
  INDEX idx_shops_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_products (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  shop_id VARCHAR(64) NULL,
  name VARCHAR(200) NULL,
  ref VARCHAR(60) NULL,
  kind VARCHAR(30) NULL,
  cat VARCHAR(30) NULL,
  price DECIMAL(12,2) NULL,
  published TINYINT NULL,
  created BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_products_shop_id (shop_id),
  INDEX idx_products_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_orders (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  shop_id VARCHAR(64) NULL,
  num VARCHAR(30) NULL,
  status VARCHAR(20) NULL,
  pay VARCHAR(20) NULL,
  total DECIMAL(12,2) NULL,
  paid TINYINT NULL,
  customer_name VARCHAR(160) NULL,
  customer_phone VARCHAR(40) NULL,
  customer_commune VARCHAR(60) NULL,
  liv_status VARCHAR(20) NULL,
  agent_id VARCHAR(64) NULL,
  created BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_orders_shop_id (shop_id),
  INDEX idx_orders_num (num),
  INDEX idx_orders_status (status),
  INDEX idx_orders_customer_phone (customer_phone),
  INDEX idx_orders_agent_id (agent_id),
  INDEX idx_orders_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_sales (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  shop_id VARCHAR(64) NULL,
  total DECIMAL(12,2) NULL,
  pay VARCHAR(20) NULL,
  created BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_sales_shop_id (shop_id),
  INDEX idx_sales_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_wallet (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  shop_id VARCHAR(64) NULL,
  type VARCHAR(30) NULL,
  amount DECIMAL(12,2) NULL,
  ref VARCHAR(80) NULL,
  created BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_wallet_shop_id (shop_id),
  INDEX idx_wallet_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_team (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  shop_id VARCHAR(64) NULL,
  name VARCHAR(160) NULL,
  role VARCHAR(30) NULL,
  phone VARCHAR(40) NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_team_shop_id (shop_id),
  INDEX idx_team_phone (phone)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_boosts (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  shop_id VARCHAR(64) NULL,
  target VARCHAR(10) NULL,
  product_id VARCHAR(64) NULL,
  status VARCHAR(20) NULL,
  price DECIMAL(12,2) NULL,
  start_at BIGINT NULL,
  end_at BIGINT NULL,
  created BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_boosts_shop_id (shop_id),
  INDEX idx_boosts_status (status),
  INDEX idx_boosts_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_agents (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  name VARCHAR(160) NULL,
  phone VARCHAR(40) NULL,
  owner VARCHAR(10) NULL,
  account_id VARCHAR(64) NULL,
  commune VARCHAR(60) NULL,
  status VARCHAR(20) NULL,
  online TINYINT NULL,
  created BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_agents_phone (phone),
  INDEX idx_agents_account_id (account_id),
  INDEX idx_agents_status (status),
  INDEX idx_agents_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_msgs (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  shop_id VARCHAR(64) NULL,
  thread VARCHAR(100) NULL,
  sender VARCHAR(10) NULL,
  created BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_msgs_shop_id (shop_id),
  INDEX idx_msgs_thread (thread),
  INDEX idx_msgs_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_reviews (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  shop_id VARCHAR(64) NULL,
  order_id VARCHAR(64) NULL,
  stars TINYINT NULL,
  created BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_reviews_shop_id (shop_id),
  INDEX idx_reviews_order_id (order_id),
  INDEX idx_reviews_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_reports (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  shop_id VARCHAR(64) NULL,
  product_id VARCHAR(64) NULL,
  status VARCHAR(20) NULL,
  created BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_reports_shop_id (shop_id),
  INDEX idx_reports_status (status),
  INDEX idx_reports_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_disputes (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  shop_id VARCHAR(64) NULL,
  order_id VARCHAR(64) NULL,
  status VARCHAR(20) NULL,
  created BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_disputes_shop_id (shop_id),
  INDEX idx_disputes_order_id (order_id),
  INDEX idx_disputes_status (status),
  INDEX idx_disputes_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_recov (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  shop_id VARCHAR(64) NULL,
  order_id VARCHAR(64) NULL,
  status VARCHAR(20) NULL,
  created BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_recov_shop_id (shop_id),
  INDEX idx_recov_order_id (order_id),
  INDEX idx_recov_status (status),
  INDEX idx_recov_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_measures (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  shop_id VARCHAR(64) NULL,
  status VARCHAR(20) NULL,
  created BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_measures_shop_id (shop_id),
  INDEX idx_measures_status (status),
  INDEX idx_measures_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_suppliers (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  shop_id VARCHAR(64) NULL,
  name VARCHAR(160) NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_suppliers_shop_id (shop_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_achats (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  shop_id VARCHAR(64) NULL,
  num VARCHAR(30) NULL,
  status VARCHAR(20) NULL,
  total DECIMAL(12,2) NULL,
  created BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_achats_shop_id (shop_id),
  INDEX idx_achats_num (num),
  INDEX idx_achats_status (status),
  INDEX idx_achats_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_devis (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  shop_id VARCHAR(64) NULL,
  num VARCHAR(30) NULL,
  status VARCHAR(20) NULL,
  total DECIMAL(12,2) NULL,
  created BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_devis_shop_id (shop_id),
  INDEX idx_devis_num (num),
  INDEX idx_devis_status (status),
  INDEX idx_devis_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_demos (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  name VARCHAR(160) NULL,
  phone VARCHAR(40) NULL,
  status VARCHAR(20) NULL,
  created BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_demos_phone (phone),
  INDEX idx_demos_status (status),
  INDEX idx_demos_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_audit (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  action VARCHAR(120) NULL,
  role VARCHAR(20) NULL,
  t BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_audit_t (t)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_admins (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  name VARCHAR(160) NULL,
  role VARCHAR(20) NULL,
  phone VARCHAR(40) NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_admins_phone (phone)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_transfers (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  account_id VARCHAR(64) NULL,
  shop_id VARCHAR(64) NULL,
  to_shop_id VARCHAR(64) NULL,
  num VARCHAR(30) NULL,
  status VARCHAR(20) NULL,
  created BIGINT NULL,
  received_at BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_transfers_account_id (account_id),
  INDEX idx_transfers_shop_id (shop_id),
  INDEX idx_transfers_to_shop_id (to_shop_id),
  INDEX idx_transfers_num (num),
  INDEX idx_transfers_status (status),
  INDEX idx_transfers_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_loyalty (
  id VARCHAR(64) NOT NULL PRIMARY KEY,
  acct VARCHAR(64) NULL,
  phone VARCHAR(40) NULL,
  name VARCHAR(160) NULL,
  points INT NULL,
  visits INT NULL,
  created BIGINT NULL,
  last_at BIGINT NULL,
  data JSON NOT NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at DATETIME(3) NULL,
  INDEX idx_loyalty_acct (acct),
  INDEX idx_loyalty_phone (phone),
  INDEX idx_loyalty_created (created)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_changes (
  seq BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  col VARCHAR(32) NOT NULL,
  doc_id VARCHAR(64) NOT NULL,
  op CHAR(1) NOT NULL,
  at DATETIME(3) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS bnb_users (
  id INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  login VARCHAR(120) NOT NULL UNIQUE,
  name VARCHAR(160) NOT NULL,
  pass_hash VARCHAR(255) NOT NULL,
  kind VARCHAR(10) NOT NULL,
  role VARCHAR(30) NOT NULL,
  account_id VARCHAR(64) NULL,
  shop_id VARCHAR(64) NULL,
  admin_id VARCHAR(64) NULL,
  active TINYINT NOT NULL DEFAULT 1,
  created_at DATETIME NOT NULL,
  last_login DATETIME NULL,
  INDEX idx_users_account (account_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE OR REPLACE VIEW bnb_v_commandes AS SELECT o.id, o.num, s.name AS boutique, o.status AS statut, o.pay AS paiement, o.total, o.paid AS paye, o.customer_name AS client, o.customer_phone AS telephone, o.customer_commune AS commune, o.liv_status AS livraison, a.name AS livreur, FROM_UNIXTIME(o.created/1000) AS cree_le FROM bnb_orders o LEFT JOIN bnb_shops s ON s.id=o.shop_id LEFT JOIN bnb_agents a ON a.id=o.agent_id;

CREATE OR REPLACE VIEW bnb_v_ventes_par_jour AS SELECT DATE(FROM_UNIXTIME(o.created/1000)) AS jour, s.name AS boutique, COUNT(*) AS commandes, SUM(o.total) AS montant FROM bnb_orders o LEFT JOIN bnb_shops s ON s.id=o.shop_id WHERE o.status='livree' GROUP BY DATE(FROM_UNIXTIME(o.created/1000)), s.name;

CREATE OR REPLACE VIEW bnb_v_caisse_par_jour AS SELECT DATE(FROM_UNIXTIME(v.created/1000)) AS jour, s.name AS boutique, COUNT(*) AS tickets, SUM(v.total) AS montant FROM bnb_sales v LEFT JOIN bnb_shops s ON s.id=v.shop_id GROUP BY DATE(FROM_UNIXTIME(v.created/1000)), s.name;

CREATE OR REPLACE VIEW bnb_v_soldes AS SELECT s.id AS shop_id, s.name AS boutique, COALESCE(SUM(w.amount),0) AS solde FROM bnb_shops s LEFT JOIN bnb_wallet w ON w.shop_id=s.id GROUP BY s.id, s.name;

CREATE OR REPLACE VIEW bnb_v_boosts AS SELECT b.id, s.name AS boutique, b.target AS cible, pr.name AS article, b.status AS statut, FROM_UNIXTIME(b.start_at/1000) AS debut, FROM_UNIXTIME(b.end_at/1000) AS fin, FROM_UNIXTIME(b.created/1000) AS demande_le FROM bnb_boosts b LEFT JOIN bnb_shops s ON s.id=b.shop_id LEFT JOIN bnb_products pr ON pr.id=b.product_id;

CREATE OR REPLACE VIEW bnb_v_transferts AS SELECT t.num, f.name AS depuis, d.name AS vers, t.status AS statut, JSON_LENGTH(t.data, '$.lines') AS lignes, FROM_UNIXTIME(t.created/1000) AS envoye_le, FROM_UNIXTIME(t.received_at/1000) AS recu_le FROM bnb_transfers t LEFT JOIN bnb_shops f ON f.id=t.shop_id LEFT JOIN bnb_shops d ON d.id=t.to_shop_id;

CREATE OR REPLACE VIEW bnb_v_fidelite AS SELECT COALESCE(c.name, l.acct) AS compte, l.name AS client, l.phone AS telephone, l.points, l.visits AS visites, FROM_UNIXTIME(l.last_at/1000) AS dernier_passage FROM bnb_loyalty l LEFT JOIN bnb_accounts c ON c.id=l.acct;

CREATE OR REPLACE VIEW bnb_v_validations AS SELECT s.name AS boutique, s.type, s.status AS statut, JSON_UNQUOTE(JSON_EXTRACT(s.data, '$.val.mod.by')) AS moderation, JSON_UNQUOTE(JSON_EXTRACT(s.data, '$.val.fin.by')) AS finance, JSON_UNQUOTE(JSON_EXTRACT(s.data, '$.val.adm.by')) AS administration, JSON_UNQUOTE(JSON_EXTRACT(s.data, '$.rejectReason')) AS motif_refus, FROM_UNIXTIME(s.created/1000) AS inscrite_le FROM bnb_shops s WHERE s.status IN ('attente','refusee') OR JSON_EXTRACT(s.data, '$.val') IS NOT NULL;

CREATE OR REPLACE VIEW bnb_v_livraisons AS SELECT o.num, s.name AS boutique, o.customer_commune AS commune_client, o.liv_status AS etat, a.name AS livreur, a.phone AS tel_livreur, FROM_UNIXTIME(o.created/1000) AS cree_le FROM bnb_orders o LEFT JOIN bnb_shops s ON s.id=o.shop_id LEFT JOIN bnb_agents a ON a.id=o.agent_id WHERE o.liv_status IS NOT NULL;
