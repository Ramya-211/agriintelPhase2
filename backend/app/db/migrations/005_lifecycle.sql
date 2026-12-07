-- Phase 9: several farms per user, plots, crop cycles, activities, daily tips. Forward-only and non-destructive.
-- A user may now own several farms: replace the unique index (the foreign key needs an index on user_id, so add the new one in the same statement).
ALTER TABLE farm_profiles ADD KEY ix_farm_user (user_id), DROP INDEX uq_farm_user;

CREATE TABLE plots (
  id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  farm_id    BIGINT UNSIGNED NOT NULL,
  name       VARCHAR(80) NOT NULL,
  area_ha    DECIMAL(10,2) NULL,
  soil_type  VARCHAR(40) NULL,
  irrigation VARCHAR(40) NULL,
  notes      VARCHAR(500) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_plot_name (farm_id, name),
  CONSTRAINT fk_plot_farm FOREIGN KEY (farm_id) REFERENCES farm_profiles (id) ON DELETE CASCADE,
  CONSTRAINT ck_plot_area CHECK (area_ha IS NULL OR area_ha > 0)
) ENGINE=InnoDB;

CREATE TABLE crop_cycles (
  id                    BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  farm_id               BIGINT UNSIGNED NOT NULL,
  plot_id               BIGINT UNSIGNED NULL,
  crop                  VARCHAR(60) NOT NULL,
  variety               VARCHAR(80) NULL,
  season                VARCHAR(20) NULL,
  area_ha               DECIMAL(10,2) NULL,
  sowing_date           DATE NULL,
  status                ENUM('planned','active','harvested','abandoned') NOT NULL DEFAULT 'planned',
  expected_harvest_start DATE NULL,
  expected_harvest_end   DATE NULL,
  expected_is_estimate  TINYINT(1) NOT NULL DEFAULT 0,
  actual_harvest_date   DATE NULL,
  harvest_quantity      DECIMAL(12,2) NULL,
  harvest_unit          ENUM('kg','quintal','tonne') NULL,
  expenses_inr          DECIMAL(12,2) NULL,
  loss_percent          DECIMAL(5,2) NULL,
  loss_notes            VARCHAR(500) NULL,
  notes                 VARCHAR(1000) NULL,
  created_at            DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at            DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_cycle_farm (farm_id, status),
  KEY ix_cycle_sowing (farm_id, sowing_date),
  CONSTRAINT fk_cycle_farm FOREIGN KEY (farm_id) REFERENCES farm_profiles (id) ON DELETE CASCADE,
  CONSTRAINT fk_cycle_plot FOREIGN KEY (plot_id) REFERENCES plots (id) ON DELETE SET NULL,
  CONSTRAINT ck_cycle_area CHECK (area_ha IS NULL OR area_ha > 0),
  CONSTRAINT ck_cycle_qty CHECK (harvest_quantity IS NULL OR harvest_quantity >= 0),
  CONSTRAINT ck_cycle_loss CHECK (loss_percent IS NULL OR loss_percent BETWEEN 0 AND 100)
) ENGINE=InnoDB;

CREATE TABLE crop_activities (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  farm_id      BIGINT UNSIGNED NOT NULL,
  cycle_id     BIGINT UNSIGNED NULL,
  kind         ENUM('sowing','irrigation','fertilizer','weeding','pest_monitoring','harvest','other') NOT NULL,
  title        VARCHAR(160) NOT NULL,
  due_date     DATE NOT NULL,
  is_estimate  TINYINT(1) NOT NULL DEFAULT 0,
  status       ENUM('pending','done','skipped') NOT NULL DEFAULT 'pending',
  completed_on DATE NULL,
  notes        VARCHAR(500) NULL,
  source       VARCHAR(40) NOT NULL DEFAULT 'user',
  created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_act_farm_due (farm_id, status, due_date),
  KEY ix_act_cycle (cycle_id),
  CONSTRAINT fk_act_farm FOREIGN KEY (farm_id) REFERENCES farm_profiles (id) ON DELETE CASCADE,
  CONSTRAINT fk_act_cycle FOREIGN KEY (cycle_id) REFERENCES crop_cycles (id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE daily_tips (
  id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id   BIGINT UNSIGNED NOT NULL,
  tip_date  DATE NOT NULL,
  tip_key   VARCHAR(80) NOT NULL,
  topic     VARCHAR(40) NOT NULL,
  scope     ENUM('personal','general') NOT NULL,
  title     VARCHAR(160) NOT NULL,
  body      VARCHAR(800) NOT NULL,
  why       VARCHAR(500) NOT NULL,
  source    VARCHAR(200) NOT NULL,
  link      VARCHAR(120) NULL,
  cycle_id  BIGINT UNSIGNED NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_tip_user_date (user_id, tip_date),
  KEY ix_tip_user_key (user_id, tip_key),
  CONSTRAINT fk_tip_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB;

ALTER TABLE analysis_runs ADD COLUMN crop_cycle_id BIGINT UNSIGNED NULL, ADD KEY ix_runs_cycle (crop_cycle_id);
