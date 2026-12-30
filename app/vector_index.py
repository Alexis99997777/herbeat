"""Schema vector database.

A small in-memory vector store over (hospital, table, columns) and measure
descriptions. The primary embedding backend is BGE-small-en-v1.5 (384 dims),
loaded lazily via `app.retrieval.embedder`. If sentence-transformers is not
available the module falls back to a hashed bag-of-words + character trigram
stand-in so unit tests and mock-only deployments still work.

Docs are embedded without a prefix; queries use BGE's retrieval prefix —
`SchemaIndex.add` takes the doc path, `SchemaIndex.search` takes the query
path."""
from __future__ import annotations

import hashlib
import logging
import math
import re

log = logging.getLogger("herbeat.vector_index")

_FALLBACK_DIM = 1024
_BGE_DIM = 384


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    grams = [w[i:i + 3] for w in words if len(w) > 3 for i in range(len(w) - 2)]
    return words + words + grams  # words count double


def _hash_embed(text: str, dim: int = _FALLBACK_DIM) -> list[float]:
    v = [0.0] * dim
    for t in _tokens(text):
        h = int(hashlib.md5(t.encode()).hexdigest(), 16)
        v[h % dim] += 1.0 if (h >> 12) & 1 else -1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _try_bge():
    """Return (encode_doc, encode_query) or None if sentence-transformers is
    unavailable. Encoders are the BGE singleton in app.retrieval.embedder."""
    try:
        from .retrieval import embedder
        # Warm up once so load errors surface here rather than on first query.
        embedder.encode(["."])
    except Exception as e:  # noqa: BLE001
        log.info("schema index: BGE unavailable (%s); using hashed BoW fallback", e)
        return None
    return embedder


def embed_doc(text: str) -> list[float]:
    bge = _BACKEND
    if bge is None:
        return _hash_embed(text)
    return bge.encode([text])[0]


def embed_query(text: str) -> list[float]:
    bge = _BACKEND
    if bge is None:
        return _hash_embed(text)
    return bge.encode_query(text)


# Back-compat: some callers imported `embed`. Treat it as the doc path.
embed = embed_doc


def cosine(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


class SchemaIndex:
    def __init__(self):
        self.docs: list[dict] = []

    def add(self, kind: str, ref: dict, text: str):
        self.docs.append({"kind": kind, "ref": ref, "text": text, "vec": embed_doc(text)})

    def search(self, query: str, kind: str | None = None, k: int = 8) -> list[dict]:
        q = embed_query(query)
        hits = [
            {"kind": d["kind"], "ref": d["ref"], "text": d["text"], "score": round(cosine(q, d["vec"]), 3)}
            for d in self.docs if kind is None or d["kind"] == kind
        ]
        return sorted(hits, key=lambda h: -h["score"])[:k]

    def __len__(self):
        return len(self.docs)


# Resolve the backend once at import time — vectors stored in the index must
# use a consistent embedding space, so we don't allow switching mid-session.
_BACKEND = _try_bge()
DIM = _BGE_DIM if _BACKEND is not None else _FALLBACK_DIM
