CREATE TABLE IF NOT EXISTS f_orders (
 id VARCHAR(36) PRIMARY KEY, user_id BIGINT NOT NULL, request_key VARCHAR(80) NOT NULL,
 request_hash CHAR(64) NOT NULL, serve_id BIGINT NOT NULL, city_code VARCHAR(20) NOT NULL,
 service_name VARCHAR(255) NOT NULL, total_cents BIGINT NOT NULL,
 appointment_at DATETIME(6) NOT NULL, status VARCHAR(24) NOT NULL,
 provider_id BIGINT NULL, version INT NOT NULL DEFAULT 0,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 UNIQUE KEY uk_order_request(user_id,request_key), KEY ix_order_user(user_id,created_at),
 KEY ix_order_state(status,updated_at)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_outbox (
 id VARCHAR(36) PRIMARY KEY, order_id VARCHAR(36) NOT NULL, event_type VARCHAR(40) NOT NULL,
 payload JSON NOT NULL, status VARCHAR(20) NOT NULL DEFAULT 'PENDING', attempts INT NOT NULL DEFAULT 0,
 next_attempt_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 lease_owner VARCHAR(36), lease_until DATETIME(6), last_error VARCHAR(1000),
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), sent_at DATETIME(6),
 KEY ix_outbox_dispatch(status,next_attempt_at,lease_until), KEY ix_event_order(order_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_consumed (
 event_id VARCHAR(36) PRIMARY KEY, order_id VARCHAR(36) NOT NULL,
 consumed_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_fulfillment (
 order_id VARCHAR(36) PRIMARY KEY, event_id VARCHAR(36) NOT NULL,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_faults (
 order_id VARCHAR(36) PRIMARY KEY, fault_type VARCHAR(40) NOT NULL,
 enabled BOOLEAN NOT NULL, updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_audit (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, operation_id VARCHAR(80) NOT NULL UNIQUE,
 action VARCHAR(40) NOT NULL, entity_id VARCHAR(80) NOT NULL, request_hash CHAR(64) NOT NULL,
 actor VARCHAR(40) NOT NULL, details VARCHAR(1000), created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_coupon_activity (
 id VARCHAR(36) PRIMARY KEY, stock INT NOT NULL, remaining INT NOT NULL,
 enabled BOOLEAN NOT NULL DEFAULT TRUE, status INT NOT NULL DEFAULT 1,
 updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_coupon_claim (
 activity_id VARCHAR(36) NOT NULL, user_id BIGINT NOT NULL,
 status INT NOT NULL DEFAULT 1,user_name VARCHAR(100),user_phone VARCHAR(30),use_time DATETIME(6),
 updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), PRIMARY KEY(activity_id,user_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_archives (
 order_id VARCHAR(36) PRIMARY KEY, user_id BIGINT NOT NULL, checksum CHAR(64) NOT NULL,
 archived_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), KEY ix_archive_user(user_id,archived_at)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_order_requests (
 user_id BIGINT NOT NULL, request_key VARCHAR(80) NOT NULL, request_hash CHAR(64) NOT NULL,
 order_id VARCHAR(36) NOT NULL, PRIMARY KEY(user_id,request_key), UNIQUE KEY uk_request_order(order_id)
) ENGINE=InnoDB;
INSERT IGNORE INTO f_order_requests(user_id,request_key,request_hash,order_id)
 SELECT user_id,request_key,request_hash,id FROM f_orders;
CREATE TABLE IF NOT EXISTS f_coupon_faults (
 activity_id VARCHAR(36) PRIMARY KEY, persistence_failure BOOLEAN NOT NULL DEFAULT FALSE
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_order_details (
 order_id VARCHAR(36) PRIMARY KEY, quantity INT NOT NULL DEFAULT 1, discount_cents BIGINT NOT NULL DEFAULT 0,
 payable_cents BIGINT NOT NULL, pay_status VARCHAR(20) NOT NULL DEFAULT 'UNPAID',
 service_json JSON, address_json JSON, lon DECIMAL(11,7), lat DECIMAL(10,7), coupon_activity_id VARCHAR(36),
 provider_type INT, staff_id BIGINT, hidden BOOLEAN NOT NULL DEFAULT FALSE,
 paid_at DATETIME(6), completed_at DATETIME(6)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_activity_details (
 activity_id VARCHAR(36) PRIMARY KEY,name VARCHAR(120) NOT NULL,discount_cents BIGINT NOT NULL,
 threshold_cents BIGINT NOT NULL,starts_at DATETIME(6) NOT NULL,expires_at DATETIME(6) NOT NULL
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_coupon_usage (
 activity_id VARCHAR(36) NOT NULL,user_id BIGINT NOT NULL,order_id VARCHAR(36) NOT NULL,
 status VARCHAR(20) NOT NULL,PRIMARY KEY(activity_id,user_id),KEY ix_usage_order(order_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_payments (
 id VARCHAR(36) PRIMARY KEY,order_id VARCHAR(36) NOT NULL UNIQUE,user_id BIGINT NOT NULL,
 amount_cents BIGINT NOT NULL,channel VARCHAR(30) NOT NULL,status VARCHAR(20) NOT NULL,
 mode VARCHAR(20) NOT NULL DEFAULT 'LEGACY_SIMULATOR',transaction_id VARCHAR(100),
 callback_id VARCHAR(100) UNIQUE,created_at DATETIME(6) DEFAULT CURRENT_TIMESTAMP(6),paid_at DATETIME(6)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_trade_bindings (
 product_order_no BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
 payment_id VARCHAR(36) NOT NULL UNIQUE,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_refunds (
 id VARCHAR(36) PRIMARY KEY,order_id VARCHAR(36) NOT NULL UNIQUE,payment_id VARCHAR(36) NOT NULL,
 amount_cents BIGINT NOT NULL,status VARCHAR(20) NOT NULL,reason VARCHAR(500),refund_no VARCHAR(36),refund_id VARCHAR(100),attempts INT NOT NULL DEFAULT 0,
 next_attempt_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),last_error VARCHAR(500),
 created_at DATETIME(6) DEFAULT CURRENT_TIMESTAMP(6),completed_at DATETIME(6)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_provider_profiles (
 provider_id BIGINT PRIMARY KEY,provider_type INT NOT NULL,city_code VARCHAR(20) NOT NULL,
 serve_ids JSON NOT NULL,lon DECIMAL(11,7) NOT NULL,lat DECIMAL(10,7) NOT NULL,
 radius_km DECIMAL(8,2) NOT NULL,capacity INT NOT NULL DEFAULT 1,enabled BOOLEAN NOT NULL DEFAULT TRUE
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_dispatch_offers (
 order_id VARCHAR(36) NOT NULL,provider_id BIGINT NOT NULL,status VARCHAR(20) NOT NULL,
 distance_km DOUBLE NOT NULL,created_at DATETIME(6) DEFAULT CURRENT_TIMESTAMP(6),
 PRIMARY KEY(order_id,provider_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_dispatch_rounds (
 order_id VARCHAR(36) PRIMARY KEY,next_round_at DATETIME(6) NOT NULL,
 round_no INT NOT NULL DEFAULT 0
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_test_failures (
 entity_id VARCHAR(80) PRIMARY KEY,failure_type VARCHAR(40) NOT NULL,enabled BOOLEAN NOT NULL
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_address_book (
 id BIGINT PRIMARY KEY,user_id BIGINT NOT NULL,name VARCHAR(120) NOT NULL,phone VARCHAR(30) NOT NULL,
 province VARCHAR(100),city VARCHAR(100),county VARCHAR(100),address VARCHAR(300) NOT NULL,
 lon DOUBLE NOT NULL,lat DOUBLE NOT NULL,KEY ix_address_user(user_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_agency_staff (
 id BIGINT PRIMARY KEY,institution_id BIGINT NOT NULL,name VARCHAR(120) NOT NULL,
 enabled BOOLEAN NOT NULL DEFAULT TRUE,KEY ix_staff_agency(institution_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_activity_rules (
 activity_id VARCHAR(36) PRIMARY KEY,type INT NOT NULL DEFAULT 1,discount_rate DECIMAL(5,2),validity_days INT NOT NULL DEFAULT 7
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_coupon_validity (
 activity_id VARCHAR(36) NOT NULL,user_id BIGINT NOT NULL,expires_at DATETIME(6) NOT NULL,PRIMARY KEY(activity_id,user_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_search_sync (
 doc_id VARCHAR(100) PRIMARY KEY,doc_json JSON NOT NULL,checksum CHAR(64) NOT NULL,
 revision BIGINT NOT NULL DEFAULT 1,updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_order_visibility (
 order_id VARCHAR(36) NOT NULL,actor_id BIGINT NOT NULL,actor_type INT NOT NULL,
 hidden_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),PRIMARY KEY(order_id,actor_id,actor_type)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS f_cancellations (
 id BIGINT AUTO_INCREMENT PRIMARY KEY,order_id VARCHAR(36) NOT NULL,actor_id BIGINT NOT NULL,
 actor_type INT NOT NULL,actor_name VARCHAR(100) NOT NULL DEFAULT '',reason VARCHAR(500) NOT NULL,previous_status VARCHAR(30) NOT NULL,
 action VARCHAR(30) NOT NULL,created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),KEY ix_cancel_order(order_id)
) ENGINE=InnoDB;

-- Pending work is removed only when a terminal result has been saved in f_refunds.
CREATE TABLE IF NOT EXISTS f_refund_tasks (
 order_id VARCHAR(36) PRIMARY KEY,created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;
