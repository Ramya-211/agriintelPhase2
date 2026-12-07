-- Phase 6: alerts carry the rule that produced them, their evidence and source, and an audit trail.
-- All additions are nullable / new, so Phase 3-5 code and data keep working unchanged.
ALTER TABLE alerts
  ADD COLUMN rule_id VARCHAR(60) NULL,
  ADD COLUMN evidence_json JSON NULL,
  ADD COLUMN updated_at DATETIME NULL,
  ADD COLUMN resolved_reason VARCHAR(20) NULL;

CREATE TABLE alert_events (
  id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  alert_id   BIGINT UNSIGNED NOT NULL,
  event      ENUM('created','updated','escalated','read','resolved') NOT NULL,
  detail_json JSON NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_alert_events_alert (alert_id, created_at),
  CONSTRAINT fk_alert_events_alert FOREIGN KEY (alert_id) REFERENCES alerts (id) ON DELETE CASCADE
) ENGINE=InnoDB;
