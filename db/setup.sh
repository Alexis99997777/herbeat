#!/usr/bin/env bash
# Creates the 4 hospital databases and the central hub. Safe to run on an empty server.
# Uses the standard libpq env vars: PGHOST, PGPORT, PGUSER, PGPASSWORD (a superuser).
#   FDW_HOST  host the hub uses to reach the hospital DBs (default: unix socket dir)
#   FDW_PORT  default 5432
#   AGENT_PASSWORD  password for the read-only API role (default: agent_reader)
set -euo pipefail
cd "$(dirname "$0")/sql"
FDW_HOST="${FDW_HOST:-/var/run/postgresql}"
FDW_PORT="${FDW_PORT:-${PGPORT:-5432}}"
AGENT_PASSWORD="${AGENT_PASSWORD:-agent_reader}"
AGENT_WRITER_PASSWORD="${AGENT_WRITER_PASSWORD:-agent_writer}"
PSQL=(psql -v ON_ERROR_STOP=1 -q)

for pair in uw_medicine:uw swedish:swedish evergreen:evergreen virginia_mason:vmason; do
  db="${pair%%:*}"; name="${pair##*:}"
  echo "• creating hospital database $db"
  "${PSQL[@]}" -d postgres -c "CREATE DATABASE $db"
  "${PSQL[@]}" -d "$db" -f hospital_schema.sql -f "seed_$name.sql" -f "synthetic_$name.sql"
  "${PSQL[@]}" -d "$db" -c "GRANT SELECT ON ALL TABLES IN SCHEMA ehr TO hospital_reader"
done

echo "• creating central hub database agent_hub (postgres_fdw → 4 hospitals)"
"${PSQL[@]}" -d postgres -c "CREATE DATABASE agent_hub"
"${PSQL[@]}" -d agent_hub -v fdw_host="$FDW_HOST" -v fdw_port="$FDW_PORT" -v agent_password="$AGENT_PASSWORD" -f central.sql

# Enable pgvector (needs superuser; image is pgvector/pgvector so the extension is prebuilt).
echo "• enabling pgvector extension"
"${PSQL[@]}" -d agent_hub -c "CREATE EXTENSION IF NOT EXISTS vector"

# Agent memory schema (agent_mem.*) — must run before retrieval.sql because
# retrieval.sql grants on agent_writer, which is defined here.
echo "• applying agent memory schema"
"${PSQL[@]}" -d agent_hub -v agent_writer_password="$AGENT_WRITER_PASSWORD" -f agent_memory.sql

# Hybrid retrieval index (portal.report_chunks + GIN + btree + pgvector).
# Chunks are populated separately via `python -m app.retrieval.ingest`.
echo "• applying retrieval migration"
"${PSQL[@]}" -d agent_hub -f retrieval.sql
echo "✓ database ready"
