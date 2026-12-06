"""Schema vector database.

A tiny in-memory vector store over (hospital, table, columns) and measure
descriptions. Embeddings are hashed bag-of-words + character trigrams, so it
runs with no model download. To use a real embedding model, replace
`embed()`; to use pgvector, replace `SchemaIndex.search()`."""
import hashlib
import math
import re

DIM = 1024


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    grams = [w[i:i + 3] for w in words if len(w) > 3 for i in range(len(w) - 2)]
    return words + words + grams  # words count double


def embed(text: str) -> list[float]:
    v = [0.0] * DIM
    for t in _tokens(text):
        h = int(hashlib.md5(t.encode()).hexdigest(), 16)
        v[h % DIM] += 1.0 if (h >> 12) & 1 else -1.0
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def cosine(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


class SchemaIndex:
    def __init__(self):
        self.docs: list[dict] = []

    def add(self, kind: str, ref: dict, text: str):
        self.docs.append({"kind": kind, "ref": ref, "text": text, "vec": embed(text)})

    def search(self, query: str, kind: str | None = None, k: int = 8) -> list[dict]:
        q = embed(query)
        hits = [
            {"kind": d["kind"], "ref": d["ref"], "text": d["text"], "score": round(cosine(q, d["vec"]), 3)}
            for d in self.docs if kind is None or d["kind"] == kind
        ]
        return sorted(hits, key=lambda h: -h["score"])[:k]

    def __len__(self):
        return len(self.docs)
