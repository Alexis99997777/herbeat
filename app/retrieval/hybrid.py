"""Patient-scoped hybrid retrieval: BM25 ∪ dense cosine, fused with RRF.

Query path:
  1) Encode the question once with BGE (`encode_query`).
  2) Two independent ranked lists under WHERE patient_id = $pid:
       - dense: ORDER BY embedding <=> $qvec        (cosine distance)
       - lex:   WHERE tsv @@ plainto_tsquery($q) ORDER BY ts_rank_cd(...)
  3) RRF (k=60) combines ranks — no score normalisation needed.
  4) Return the top-k rows with a short excerpt.

If dense encoding fails (model not installed / import errors), we gracefully
fall back to lexical-only so the agent still gets something."""
from __future__ import annotations

import logging
from typing import Any

from .. import config

log = logging.getLogger("herbeat.retrieval.hybrid")

_RRF_K = 60
_CANDIDATES_PER_SIGNAL = 20
_EXCERPT_CHARS = 320


def search(query: str, patient_id: str, k: int = 5) -> list[dict]:
    """Return up to k hybrid-ranked chunks for this patient. Empty list if
    the patient has no chunks or both signals return nothing."""
    if not query or not patient_id:
        return []

    qvec = _try_encode(query)

    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(config.DATABASE_URL, row_factory=dict_row, autocommit=True) as conn:
        dense_rows = _dense_rank(conn, query if qvec is None else qvec, patient_id, qvec is not None)
        lex_rows = _lexical_rank(conn, query, patient_id)
        fused = _rrf_fuse(dense_rows, lex_rows, k=k)
        if not fused:
            return []
        ids = [c["chunk_id"] for c in fused]
        detail = _fetch_detail(conn, ids)

    by_id = {d["chunk_id"]: d for d in detail}
    out: list[dict] = []
    for c in fused:
        d = by_id.get(c["chunk_id"])
        if not d:
            continue
        out.append({
            "chunk_id": d["chunk_id"],
            "report_id": d["report_id"],
            "source_hospital": d["source_hospital"],
            "date": d["report_date"].isoformat() if d.get("report_date") else "",
            "report_type": d["report_type"],
            "title": d.get("title"),
            "excerpt": (d["body"] or "")[:_EXCERPT_CHARS],
            "score": round(c["rrf"], 4),
        })
    return out


def _try_encode(query: str):
    try:
        from . import embedder
        return embedder.encode_query(query)
    except Exception as e:  # noqa: BLE001  — sentence-transformers not installed / model load failure
        log.warning("dense encoding unavailable (%s); falling back to lexical only", e)
        return None


def _dense_rank(conn, query_or_vec: Any, patient_id: str, have_vec: bool) -> list[dict]:
    """Return chunks ordered by cosine distance. If we don't have a vector
    (model unavailable), skip this signal."""
    if not have_vec:
        return []
    # pgvector accepts a Python list via the registered adapter; format as a
    # vector literal string to avoid a hard dependency on the pgvector adapter.
    vec_literal = "[" + ",".join(f"{x:.6f}" for x in query_or_vec) + "]"
    rows = conn.execute(
        """
        SELECT chunk_id
          FROM portal.report_chunks
         WHERE patient_id = %s AND embedding IS NOT NULL
         ORDER BY embedding <=> %s::vector
         LIMIT %s
        """,
        (patient_id, vec_literal, _CANDIDATES_PER_SIGNAL),
    ).fetchall()
    return [dict(r, rank=i + 1) for i, r in enumerate(rows)]


def _lexical_rank(conn, query: str, patient_id: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT chunk_id
          FROM portal.report_chunks
         WHERE patient_id = %s AND tsv @@ plainto_tsquery('english', %s)
         ORDER BY ts_rank_cd(tsv, plainto_tsquery('english', %s)) DESC
         LIMIT %s
        """,
        (patient_id, query, query, _CANDIDATES_PER_SIGNAL),
    ).fetchall()
    return [dict(r, rank=i + 1) for i, r in enumerate(rows)]


def _rrf_fuse(dense: list[dict], lex: list[dict], k: int) -> list[dict]:
    scores: dict[int, float] = {}
    for r in dense:
        scores[r["chunk_id"]] = scores.get(r["chunk_id"], 0.0) + 1.0 / (_RRF_K + r["rank"])
    for r in lex:
        scores[r["chunk_id"]] = scores.get(r["chunk_id"], 0.0) + 1.0 / (_RRF_K + r["rank"])
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])[:k]
    return [{"chunk_id": cid, "rrf": s} for cid, s in ranked]


def _fetch_detail(conn, chunk_ids: list[int]) -> list[dict]:
    rows = conn.execute(
        """
        SELECT chunk_id, report_id, patient_id, source_hospital, report_date,
               report_type, title, body
          FROM portal.report_chunks
         WHERE chunk_id = ANY(%s)
        """,
        (chunk_ids,),
    ).fetchall()
    return [dict(r) for r in rows]
