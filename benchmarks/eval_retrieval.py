"""Retrieval quality eval for app.retrieval.hybrid.

Reads a JSONL golden set (one row per query) and reports Recall@k, MRR, and
per-query hit/miss. Optional --compare runs both the hybrid search and a
lexical-only baseline (BM25 via tsvector) so you can see what the dense signal
actually buys on this corpus.

Golden row shape:
  {"query": str,
   "patient_id": str,
   "relevant_report_ids": [str, ...],   # treated as the gold set
   "notes": str}                        # free-text, for humans

Hit semantics: a retrieved chunk "hits" if its report_id is in
relevant_report_ids. Multiple chunks from the same report count as one hit.

Usage:
    python -m benchmarks.eval_retrieval                  # default golden set, k=5
    python -m benchmarks.eval_retrieval --k 10
    python -m benchmarks.eval_retrieval --golden path.jsonl --compare"""
from __future__ import annotations

import argparse
import json
import logging
import pathlib
import sys
import time

log = logging.getLogger("herbeat.eval.retrieval")

_DEFAULT_GOLDEN = pathlib.Path(__file__).parent / "retrieval_golden.jsonl"


def _load(path: pathlib.Path) -> list[dict]:
    rows: list[dict] = []
    with path.open() as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as e:
                log.warning("skipping malformed line %d: %s", i, e)
    return rows


def _lexical_only(query: str, patient_id: str, k: int) -> list[dict]:
    """Baseline: BM25 via Postgres FTS only. Mirrors hybrid._lexical_rank but
    returns the full snippet shape so the comparison is apples-to-apples."""
    import psycopg
    from psycopg.rows import dict_row
    from app import config  # noqa: PLC0415

    with psycopg.connect(config.DATABASE_URL, row_factory=dict_row, autocommit=True) as conn:
        rows = conn.execute(
            """
            SELECT chunk_id, report_id, source_hospital, report_date, report_type,
                   title, body
              FROM portal.report_chunks
             WHERE patient_id = %s AND tsv @@ plainto_tsquery('english', %s)
             ORDER BY ts_rank_cd(tsv, plainto_tsquery('english', %s)) DESC
             LIMIT %s
            """,
            (patient_id, query, query, k),
        ).fetchall()
    return [{"chunk_id": r["chunk_id"], "report_id": r["report_id"]} for r in rows]


def _score(hits: list[dict], gold: set[str]) -> dict:
    """Recall@k (did any gold report appear?) and MRR over report_ids."""
    report_ids_seen: list[str] = []
    for h in hits:
        rid = h.get("report_id")
        if rid and rid not in report_ids_seen:
            report_ids_seen.append(rid)
    rank_of_first_gold = next(
        (i + 1 for i, rid in enumerate(report_ids_seen) if rid in gold), 0
    )
    return {
        "hit": bool(rank_of_first_gold),
        "rank_of_first_gold": rank_of_first_gold,
        "rr": (1.0 / rank_of_first_gold) if rank_of_first_gold else 0.0,
        "retrieved_ids": report_ids_seen,
    }


def _run_one(method: str, query: str, patient_id: str, k: int) -> tuple[list[dict], float]:
    t0 = time.perf_counter()
    if method == "hybrid":
        from app.retrieval import search  # noqa: PLC0415
        hits = search(query, patient_id, k=k)
    elif method == "lexical":
        hits = _lexical_only(query, patient_id, k)
    else:
        raise ValueError(f"unknown method: {method}")
    return hits, time.perf_counter() - t0


def _format_report(method: str, rows: list[dict]) -> None:
    n = len(rows)
    if n == 0:
        print(f"[{method}] no rows evaluated")
        return
    hits = sum(1 for r in rows if r["hit"])
    mrr = sum(r["rr"] for r in rows) / n
    print(f"\n[{method}]  Recall@k = {hits}/{n} = {hits / n:.2%}   MRR = {mrr:.3f}")
    print("-" * 70)
    for r in rows:
        mark = "✓" if r["hit"] else "✗"
        q = r["query"][:50]
        rank = r["rank_of_first_gold"] or "-"
        ids = ",".join(r["retrieved_ids"][:3]) or "(none)"
        print(f"  {mark} rank={rank:>3}  ms={r['ms']:>5}  {q:<52} → {ids}")


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    ap = argparse.ArgumentParser(description="Evaluate retrieval quality against a golden set.")
    ap.add_argument("--golden", default=str(_DEFAULT_GOLDEN), help="Path to a JSONL golden file.")
    ap.add_argument("--k", type=int, default=5, help="Top-k cutoff.")
    ap.add_argument("--compare", action="store_true",
                    help="Also run lexical-only baseline and report side-by-side.")
    args = ap.parse_args(argv)

    golden = _load(pathlib.Path(args.golden))
    if not golden:
        print(f"no golden queries in {args.golden}", file=sys.stderr)
        return 2
    runnable = [g for g in golden if g.get("relevant_report_ids")]
    if not runnable:
        print(f"⚠  {len(golden)} golden queries loaded, but 0 have "
              f"'relevant_report_ids' filled in — fill those first "
              f"(scores will all be 0 otherwise).", file=sys.stderr)
    # Run anyway; hits will simply be 0 until gold ids are populated.

    methods = ["hybrid"] + (["lexical"] if args.compare else [])
    per_method: dict[str, list[dict]] = {m: [] for m in methods}

    for g in golden:
        gold = set(g.get("relevant_report_ids") or [])
        for m in methods:
            hits, elapsed = _run_one(m, g["query"], g["patient_id"], args.k)
            scored = _score(hits, gold)
            scored.update({"query": g["query"], "patient_id": g["patient_id"], "ms": int(elapsed * 1000)})
            per_method[m].append(scored)

    for m in methods:
        _format_report(m, per_method[m])
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
