"""Ingestion CLI: read portal.reports, chunk + embed, upsert into
portal.report_chunks.

Usage:
    python -m app.retrieval.ingest                # ingest all reports
    python -m app.retrieval.ingest --patient UW-A # one patient only
    python -m app.retrieval.ingest --rebuild      # TRUNCATE first

The writer connection URL comes from MEMORY_DATABASE_URL (which has write
privileges in db/init/setup.sh) — DATABASE_URL is read-only for the app role.
Idempotent: re-running without --rebuild skips reports whose chunk count is
already correct."""
from __future__ import annotations

import argparse
import logging
import sys
import time

from .. import config
from . import chunker, embedder

log = logging.getLogger("herbeat.retrieval.ingest")

_BATCH = 32


def _writer_dsn() -> str:
    # MEMORY_DATABASE_URL points at the same cluster with write privileges.
    # Fall back to DATABASE_URL so a dev without the memory role still ingests.
    return getattr(config, "MEMORY_DATABASE_URL", None) or config.DATABASE_URL


def _already_ingested(conn, report_id: str, expected: int) -> bool:
    row = conn.execute(
        "SELECT COUNT(*) AS c FROM portal.report_chunks WHERE report_id = %s",
        (report_id,),
    ).fetchone()
    return row and row["c"] == expected


def _ingest_report(conn, r: dict) -> int:
    pieces = chunker.chunk(r["body"])
    if not pieces:
        return 0
    if _already_ingested(conn, r["report_id"], len(pieces)):
        return 0

    conn.execute("DELETE FROM portal.report_chunks WHERE report_id = %s", (r["report_id"],))

    inserted = 0
    for i in range(0, len(pieces), _BATCH):
        batch = pieces[i:i + _BATCH]
        vecs = embedder.encode(batch)
        for idx, (piece, vec) in enumerate(zip(batch, vecs), start=i):
            vec_literal = "[" + ",".join(f"{x:.6f}" for x in vec) + "]"
            conn.execute(
                """
                INSERT INTO portal.report_chunks
                  (report_id, patient_id, source_hospital, report_date, report_type,
                   title, chunk_idx, body, embedding)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::vector)
                """,
                (r["report_id"], r["patient_id"], r["source_hospital"], r["report_date"],
                 r["report_type"], r.get("title"), idx, piece, vec_literal),
            )
            inserted += 1
    return inserted


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    ap = argparse.ArgumentParser(description="Chunk + embed portal.reports into portal.report_chunks.")
    ap.add_argument("--patient", help="Restrict to one patient_id.")
    ap.add_argument("--rebuild", action="store_true", help="TRUNCATE portal.report_chunks before ingesting.")
    args = ap.parse_args(argv)

    import psycopg
    from psycopg.rows import dict_row

    t0 = time.perf_counter()
    with psycopg.connect(_writer_dsn(), row_factory=dict_row, autocommit=True) as conn:
        if args.rebuild:
            log.info("rebuild: truncating portal.report_chunks")
            conn.execute("TRUNCATE portal.report_chunks RESTART IDENTITY")

        where = "WHERE patient_id = %s" if args.patient else ""
        params = (args.patient,) if args.patient else ()
        reports = conn.execute(
            f"""
            SELECT report_id, patient_id, source_hospital, report_date, report_type, title, body
              FROM portal.reports {where}
             ORDER BY patient_id, report_date
            """,
            params,
        ).fetchall()
        log.info("scanning %d report(s)", len(reports))

        total_chunks = 0
        touched_reports = 0
        for r in reports:
            n = _ingest_report(conn, dict(r))
            if n:
                touched_reports += 1
                total_chunks += n
                log.info("%s: %d chunk(s)", r["report_id"], n)

    log.info("done — %d new chunk(s) across %d report(s) in %.1fs",
             total_chunks, touched_reports, time.perf_counter() - t0)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
