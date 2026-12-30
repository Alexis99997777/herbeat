#!/usr/bin/env bash
# Run by the postgres Docker image on first start (docker-entrypoint-initdb.d).
# During init the server only listens on the unix socket, which is also what
# postgres_fdw uses to reach the hospital databases inside the same container.
set -euo pipefail
PGHOST=/var/run/postgresql PGUSER="$POSTGRES_USER" FDW_HOST=/var/run/postgresql \
  AGENT_PASSWORD="${AGENT_PASSWORD:-agent_reader}" \
  AGENT_WRITER_PASSWORD="${AGENT_WRITER_PASSWORD:-agent_writer}" bash /db/setup.sh
