"""Hybrid retrieval over portal.report_chunks.

BM25 (Postgres tsvector + GIN) + dense cosine (pgvector, BGE-small-en-v1.5)
fused with Reciprocal Rank Fusion. Every query is patient-scoped — the
btree index on patient_id is the pre-filter, so searches only touch the
current patient's chunks."""
from .hybrid import search

__all__ = ["search"]
