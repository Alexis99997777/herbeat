"""Stage 5 — send the validated SQL to PostgreSQL.

Runs in a read-only transaction with a statement timeout. The hub resolves
uw.* / swedish.* / evergreen.* / vmason.* through postgres_fdw, and
hub.percentile() turns each latest value into a population percentile."""
import time

from .. import db


def run(queries: list[dict]) -> dict:
    results, timings = {}, {}
    with db.readonly_conn() as conn:
        for q in queries:
            t0 = time.perf_counter()
            results[q["name"]] = conn.execute(q["sql"]).fetchall()
            timings[q["name"]] = int((time.perf_counter() - t0) * 1000)
    return {"results": results, "timings": timings}
