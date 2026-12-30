-- Hybrid retrieval index for portal.reports.
--
-- Two signals per chunk:
--   embedding (vector)  — dense semantic via BGE-small-en-v1.5 (384 dims)
--   tsv       (tsvector)— BM25-style lexical via Postgres FTS
--
-- Scope: every query is patient-scoped (the tool injects patient_id from the
-- session). With ~100 patients × few hundred chunks each, a btree pre-filter
-- on patient_id + exact cosine over the shortlist is faster and simpler than
-- an HNSW post-filter dance — HNSW traverses by similarity first and only
-- then applies WHERE, which can silently drop results when the filter is
-- narrow. If cross-patient search is added later, revisit: either build HNSW
-- + pgvector 0.8+ iterative_scan, or partition the table per patient.

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS portal.report_chunks (
  chunk_id        bigserial PRIMARY KEY,
  report_id       text    NOT NULL REFERENCES portal.reports(report_id) ON DELETE CASCADE,
  patient_id      text    NOT NULL,
  source_hospital text,
  report_date     date,
  report_type     text,
  title           text,
  chunk_idx       int     NOT NULL,
  body            text    NOT NULL,
  tsv             tsvector GENERATED ALWAYS AS (to_tsvector('english', body)) STORED,
  embedding       vector(384)
);

-- Patient pre-filter: every hybrid query starts with WHERE patient_id = $1.
CREATE INDEX IF NOT EXISTS report_chunks_patient
  ON portal.report_chunks (patient_id);

-- Lexical: GIN over tsv. Works under the patient btree pre-filter.
CREATE INDEX IF NOT EXISTS report_chunks_tsv_gin
  ON portal.report_chunks
  USING gin (tsv);

-- Dedupe guard: one (report_id, chunk_idx) is unique so re-ingest is idempotent.
CREATE UNIQUE INDEX IF NOT EXISTS report_chunks_unique
  ON portal.report_chunks (report_id, chunk_idx);

-- Read role needs SELECT; write role (ingestion) needs INSERT/UPDATE/DELETE.
GRANT SELECT ON portal.report_chunks TO agent_reader;
GRANT SELECT, INSERT, UPDATE, DELETE ON portal.report_chunks TO agent_writer;
GRANT USAGE, SELECT ON SEQUENCE portal.report_chunks_chunk_id_seq TO agent_writer;
