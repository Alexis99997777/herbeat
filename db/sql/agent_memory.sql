-- Agent memory schema, kept separate from the clinical schemas so the
-- generated-SQL path (agent_reader, read-only) cannot see or touch it.
-- Only an agent_writer role, configured via a dedicated connection string,
-- may read/write here. The s4 validator's allow-list already excludes
-- agent_mem, so this is defense in depth rather than the primary gate.
--
-- psql variables: agent_writer_password

CREATE SCHEMA IF NOT EXISTS agent_mem;

-- Conversation history. One row per message; freshness ordered by (ts, id)
-- so simultaneous inserts stay deterministic.
CREATE TABLE IF NOT EXISTS agent_mem.messages (
  id         bigserial PRIMARY KEY,
  thread_id  text        NOT NULL,
  mrn        text        NOT NULL,
  role       text        NOT NULL CHECK (role IN ('user','assistant','system')),
  content    text        NOT NULL,
  ts         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS messages_thread_mrn_ts
  ON agent_mem.messages (thread_id, mrn, ts DESC, id DESC);

-- Per-run scratchpad. Cleared at the end of every pipeline.run(); keys are
-- stage names (patient / plan / queries / validation_errors / facts / …).
CREATE TABLE IF NOT EXISTS agent_mem.scratchpad (
  thread_id  text        NOT NULL,
  mrn        text        NOT NULL,
  key        text        NOT NULL,
  value      jsonb       NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (thread_id, mrn, key)
);

-- Long-term facts cache. TTL is enforced at read time by the Python layer
-- (not by a trigger) so the policy stays in one place.
CREATE TABLE IF NOT EXISTS agent_mem.facts_cache (
  mrn        text        NOT NULL,
  intent     text        NOT NULL,
  facts      jsonb       NOT NULL,
  cached_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (mrn, intent)
);
CREATE INDEX IF NOT EXISTS facts_cache_cached_at
  ON agent_mem.facts_cache (cached_at);

DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'agent_writer') THEN
    CREATE ROLE agent_writer LOGIN;
  END IF;
END$$;
ALTER ROLE agent_writer PASSWORD :'agent_writer_password';
GRANT USAGE ON SCHEMA agent_mem TO agent_writer;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA agent_mem TO agent_writer;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA agent_mem TO agent_writer;
ALTER DEFAULT PRIVILEGES IN SCHEMA agent_mem
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO agent_writer;
ALTER DEFAULT PRIVILEGES IN SCHEMA agent_mem
  GRANT USAGE, SELECT ON SEQUENCES TO agent_writer;

-- Explicitly make sure agent_reader can NOT touch agent_mem, in case a
-- future seed script inadvertently widens its grants.
REVOKE ALL ON SCHEMA agent_mem FROM agent_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA agent_mem FROM agent_reader;
