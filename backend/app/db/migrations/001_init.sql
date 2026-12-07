-- AgriIntel AI schema v1. MySQL 8, InnoDB, utf8mb4. All timestamps are UTC.

CREATE TABLE users (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  email         VARCHAR(254) NOT NULL,
  name          VARCHAR(100) NOT NULL,
  password_hash VARCHAR(255) NOT NULL,
  is_demo       TINYINT(1) NOT NULL DEFAULT 0,
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_users_email (email)
) ENGINE=InnoDB;

CREATE TABLE farm_profiles (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id          BIGINT UNSIGNED NOT NULL,
  name             VARCHAR(120) NOT NULL,
  state            VARCHAR(80) NULL,
  latitude         DECIMAL(8,5) NULL,
  longitude        DECIMAL(8,5) NULL,
  area_ha          DECIMAL(10,2) NULL,
  soil_type        VARCHAR(40) NULL,
  soil_ph          DECIMAL(4,2) NULL,
  nitrogen         DECIMAL(6,1) NULL,
  phosphorus       DECIMAL(6,1) NULL,
  potassium        DECIMAL(6,1) NULL,
  irrigation       VARCHAR(40) NULL,
  current_crop     VARCHAR(60) NULL,
  season           VARCHAR(20) NULL,
  completeness_pct TINYINT UNSIGNED NOT NULL DEFAULT 0,
  created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_farm_user (user_id),
  CONSTRAINT fk_farm_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
  CONSTRAINT ck_farm_lat CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
  CONSTRAINT ck_farm_lon CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180),
  CONSTRAINT ck_farm_area CHECK (area_ha IS NULL OR area_ha > 0),
  CONSTRAINT ck_farm_ph CHECK (soil_ph IS NULL OR soil_ph BETWEEN 0 AND 14),
  CONSTRAINT ck_farm_npk CHECK ((nitrogen IS NULL OR nitrogen >= 0) AND (phosphorus IS NULL OR phosphorus >= 0) AND (potassium IS NULL OR potassium >= 0)),
  CONSTRAINT ck_farm_pct CHECK (completeness_pct <= 100)
) ENGINE=InnoDB;

CREATE TABLE model_metadata (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  task          ENUM('crop','yield','fertilizer') NOT NULL,
  algorithm     VARCHAR(80) NOT NULL,
  version       VARCHAR(40) NOT NULL,
  trained_at    DATETIME NOT NULL,
  dataset_hash  CHAR(64) NOT NULL,
  metrics_json  JSON NOT NULL,
  params_json   JSON NULL,
  artifact_path VARCHAR(255) NOT NULL,
  is_active     TINYINT(1) NOT NULL DEFAULT 1,
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_model_version (task, version),
  KEY ix_model_active (task, is_active)
) ENGINE=InnoDB;

-- Header row for every ML run; typed detail tables hang off it 1:1.
CREATE TABLE analysis_runs (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id          BIGINT UNSIGNED NOT NULL,
  farm_id          BIGINT UNSIGNED NOT NULL,
  kind             ENUM('crop','yield','fertilizer') NOT NULL,
  model_id         BIGINT UNSIGNED NULL,
  input_json       JSON NOT NULL,
  output_json      JSON NOT NULL,
  explanation_json JSON NULL,
  headline         VARCHAR(200) NOT NULL,
  is_demo          TINYINT(1) NOT NULL DEFAULT 0,
  created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_runs_user_created (user_id, created_at),
  KEY ix_runs_farm_kind (farm_id, kind, created_at),
  CONSTRAINT fk_runs_user  FOREIGN KEY (user_id)  REFERENCES users (id) ON DELETE CASCADE,
  CONSTRAINT fk_runs_farm  FOREIGN KEY (farm_id)  REFERENCES farm_profiles (id) ON DELETE CASCADE,
  CONSTRAINT fk_runs_model FOREIGN KEY (model_id) REFERENCES model_metadata (id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE crop_analyses (
  run_id          BIGINT UNSIGNED NOT NULL,
  top_crop        VARCHAR(60) NOT NULL,
  top_confidence  DECIMAL(5,4) NOT NULL,
  PRIMARY KEY (run_id),
  KEY ix_crop_top (top_crop),
  CONSTRAINT fk_crop_run FOREIGN KEY (run_id) REFERENCES analysis_runs (id) ON DELETE CASCADE,
  CONSTRAINT ck_crop_conf CHECK (top_confidence BETWEEN 0 AND 1)
) ENGINE=InnoDB;

CREATE TABLE yield_predictions (
  run_id          BIGINT UNSIGNED NOT NULL,
  crop            VARCHAR(60) NOT NULL,
  state           VARCHAR(80) NOT NULL,
  season          VARCHAR(20) NOT NULL,
  predicted_t_ha  DECIMAL(8,3) NOT NULL,
  interval_low    DECIMAL(8,3) NULL,
  interval_high   DECIMAL(8,3) NULL,
  PRIMARY KEY (run_id),
  KEY ix_yield_crop (crop),
  CONSTRAINT fk_yield_run FOREIGN KEY (run_id) REFERENCES analysis_runs (id) ON DELETE CASCADE,
  CONSTRAINT ck_yield_pos CHECK (predicted_t_ha >= 0),
  CONSTRAINT ck_yield_int CHECK ((interval_low IS NULL) = (interval_high IS NULL) AND (interval_low IS NULL OR interval_low <= interval_high))
) ENGINE=InnoDB;

CREATE TABLE fertilizer_analyses (
  run_id           BIGINT UNSIGNED NOT NULL,
  target_crop      VARCHAR(60) NULL,
  n_status         ENUM('low','optimal','high') NOT NULL,
  p_status         ENUM('low','optimal','high') NOT NULL,
  k_status         ENUM('low','optimal','high') NOT NULL,
  product          VARCHAR(80) NULL,
  product_source   ENUM('model','rule','none') NOT NULL DEFAULT 'none',
  PRIMARY KEY (run_id),
  CONSTRAINT fk_fert_run FOREIGN KEY (run_id) REFERENCES analysis_runs (id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE weather_records (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  farm_id       BIGINT UNSIGNED NOT NULL,
  provider      VARCHAR(40) NOT NULL,
  fetched_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  temp_c        DECIMAL(5,2) NULL,
  humidity_pct  DECIMAL(5,2) NULL,
  rain_mm       DECIMAL(7,2) NULL,
  wind_kmh      DECIMAL(6,2) NULL,
  payload_json  JSON NOT NULL,
  risks_json    JSON NULL,
  PRIMARY KEY (id),
  KEY ix_weather_farm_time (farm_id, fetched_at),
  CONSTRAINT fk_weather_farm FOREIGN KEY (farm_id) REFERENCES farm_profiles (id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE farm_health_snapshots (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  farm_id         BIGINT UNSIGNED NOT NULL,
  score           DECIMAL(5,2) NOT NULL,
  components_json JSON NOT NULL,
  formula_version VARCHAR(20) NOT NULL,
  created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_health_farm_time (farm_id, created_at),
  CONSTRAINT fk_health_farm FOREIGN KEY (farm_id) REFERENCES farm_profiles (id) ON DELETE CASCADE,
  CONSTRAINT ck_health_score CHECK (score BETWEEN 0 AND 100)
) ENGINE=InnoDB;

CREATE TABLE alerts (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  farm_id      BIGINT UNSIGNED NOT NULL,
  category     ENUM('weather','crop','yield','fertilizer','farm') NOT NULL,
  priority     ENUM('critical','high','medium','low','info') NOT NULL,
  title        VARCHAR(160) NOT NULL,
  what_text    TEXT NOT NULL,
  why_text     TEXT NOT NULL,
  action_text  TEXT NOT NULL,
  dedupe_key   VARCHAR(120) NOT NULL,
  source_run_id BIGINT UNSIGNED NULL,
  source_weather_id BIGINT UNSIGNED NULL,
  is_demo      TINYINT(1) NOT NULL DEFAULT 0,
  created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  read_at      DATETIME NULL,
  resolved_at  DATETIME NULL,
  -- NULL once resolved, so MySQL's unique index only constrains OPEN alerts (one open alert per rule key).
  open_key     VARCHAR(120) GENERATED ALWAYS AS (IF(resolved_at IS NULL, dedupe_key, NULL)) STORED,
  PRIMARY KEY (id),
  UNIQUE KEY uq_alert_open (farm_id, open_key),
  KEY ix_alert_list (farm_id, resolved_at, priority, created_at),
  CONSTRAINT fk_alert_farm   FOREIGN KEY (farm_id) REFERENCES farm_profiles (id) ON DELETE CASCADE,
  CONSTRAINT fk_alert_run    FOREIGN KEY (source_run_id) REFERENCES analysis_runs (id) ON DELETE SET NULL,
  CONSTRAINT fk_alert_wx     FOREIGN KEY (source_weather_id) REFERENCES weather_records (id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- Cleaned state-level yield dataset: reference data only, never user data.
CREATE TABLE reference_crop_yield (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  crop          VARCHAR(60) NOT NULL,
  crop_year     SMALLINT NOT NULL,
  season        VARCHAR(20) NOT NULL,
  state         VARCHAR(80) NOT NULL,
  area_ha       DOUBLE NOT NULL,
  production    DOUBLE NOT NULL,
  yield_t_ha    DOUBLE NOT NULL,
  annual_rainfall DOUBLE NULL,
  PRIMARY KEY (id),
  KEY ix_ref_lookup (crop, state, crop_year)
) ENGINE=InnoDB;

CREATE TABLE chat_conversations (
  id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id    BIGINT UNSIGNED NOT NULL,
  title      VARCHAR(160) NOT NULL DEFAULT 'New conversation',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_conv_user (user_id, updated_at),
  CONSTRAINT fk_conv_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE chat_messages (
  id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  conversation_id   BIGINT UNSIGNED NOT NULL,
  role              ENUM('user','assistant') NOT NULL,
  content           MEDIUMTEXT NOT NULL,
  status            ENUM('complete','error') NOT NULL DEFAULT 'complete',
  intents_json      JSON NULL,
  context_used_json JSON NULL,
  sources_json      JSON NULL,
  created_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_msg_conv (conversation_id, id),
  CONSTRAINT fk_msg_conv FOREIGN KEY (conversation_id) REFERENCES chat_conversations (id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE knowledge_documents (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  title        VARCHAR(255) NOT NULL,
  publisher    VARCHAR(160) NOT NULL,
  topic        VARCHAR(80) NULL,
  url          VARCHAR(500) NULL,
  licence      VARCHAR(120) NULL,
  review_status ENUM('curated_unreviewed','reviewed') NOT NULL DEFAULT 'curated_unreviewed',
  content_hash CHAR(64) NOT NULL,
  ingested_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_doc_hash (content_hash)
) ENGINE=InnoDB;

CREATE TABLE knowledge_chunks (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  document_id     BIGINT UNSIGNED NOT NULL,
  chunk_index     INT NOT NULL,
  section         VARCHAR(200) NULL,
  text            TEXT NOT NULL,
  token_count     INT NOT NULL,
  embedding       LONGBLOB NULL,
  embedding_model VARCHAR(120) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_chunk_pos (document_id, chunk_index),
  CONSTRAINT fk_chunk_doc FOREIGN KEY (document_id) REFERENCES knowledge_documents (id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- One source of truth for history: a read-only projection of analysis_runs.
CREATE VIEW intelligence_history AS
  SELECT id, user_id, farm_id, kind, headline, model_id, is_demo, created_at FROM analysis_runs;
