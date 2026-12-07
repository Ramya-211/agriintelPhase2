-- Phase 8: Copilot conversations, idempotent messages, document provenance.
ALTER TABLE chat_conversations
  ADD COLUMN farm_id BIGINT UNSIGNED NULL AFTER user_id,
  ADD CONSTRAINT fk_conv_farm FOREIGN KEY (farm_id) REFERENCES farm_profiles (id) ON DELETE SET NULL;

ALTER TABLE chat_messages
  ADD COLUMN client_message_id CHAR(36) NULL,
  ADD COLUMN reply_to_id BIGINT UNSIGNED NULL,
  ADD COLUMN provider VARCHAR(40) NULL,
  ADD COLUMN model VARCHAR(120) NULL,
  ADD COLUMN latency_ms INT NULL,
  ADD COLUMN input_tokens INT NULL,
  ADD COLUMN output_tokens INT NULL,
  ADD COLUMN grounding VARCHAR(30) NULL,
  ADD COLUMN evidence_status VARCHAR(20) NULL,
  ADD UNIQUE KEY uq_msg_client (conversation_id, client_message_id),
  ADD UNIQUE KEY uq_msg_reply (reply_to_id),
  ADD CONSTRAINT fk_msg_reply FOREIGN KEY (reply_to_id) REFERENCES chat_messages (id) ON DELETE CASCADE;

ALTER TABLE knowledge_documents
  ADD COLUMN source_kind ENUM('authored','published') NOT NULL DEFAULT 'authored',
  ADD COLUMN source_path VARCHAR(300) NULL,
  ADD COLUMN published_at DATE NULL,
  ADD COLUMN tags VARCHAR(200) NULL,
  ADD COLUMN updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  ADD UNIQUE KEY uq_doc_path (source_path);

ALTER TABLE knowledge_chunks
  ADD COLUMN content_hash CHAR(64) NULL,
  ADD COLUMN page INT NULL,
  ADD COLUMN ingested_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP;
