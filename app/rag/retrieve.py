"""Hybrid retrieval: BM25 + vectors, fused by reciprocal rank, then a cross-encoder reranker."""
import math
import re
from collections import Counter
from functools import cached_property

import numpy as np

from . import corpus

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
MODEL_CACHE = corpus.DATA.parent / "models"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "   # what bge v1.5 was trained with

RRF_K = 60           # standard constant from Cormack et al. 2009
CANDIDATES = 20      # taken from each retriever
RERANK = 25          # best of the fused list, passed to the cross-encoder

# Chart shorthand and drug names -> the words the guidelines use. Added to the query in brackets, for every retriever.
SYNONYMS = {
    "bp": "blood pressure", "htn": "hypertension", "hdp": "hypertensive disorders of pregnancy", "gdm": "gestational diabetes",
    "ogtt": "oral glucose tolerance test", "apo": "adverse pregnancy outcome", "cvd": "cardiovascular disease",
    "sga": "small for gestational age", "chc": "combined hormonal contraceptive", "pill": "combined oral contraceptive",
    "ring": "combined hormonal contraceptive", "crp": "C-reactive protein", "nursing": "breastfeeding, lactation", "nurse": "breastfeeding, lactation", "acei": "ACE inhibitor", "arb": "angiotensin receptor blocker",
}
SYNONYMS |= dict.fromkeys(("enalapril", "lisinopril", "captopril", "ramipril", "benazepril"), "ACE inhibitor")
SYNONYMS |= dict.fromkeys(("losartan", "valsartan", "candesartan", "olmesartan", "irbesartan", "telmisartan"), "angiotensin receptor blocker")
SYNONYMS |= dict.fromkeys(("atorvastatin", "rosuvastatin", "simvastatin", "pravastatin"), "statin")
STOP = set("a an the of in on for to and or is are be with by at as from that this it her she patient should what when how do does".split())


def tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z]+|\d+(?:\.\d+)?", text.lower().replace("pre-eclampsia", "preeclampsia"))
    return [re.sub(r"(?<=[a-z]{3})s$", "", w) for w in words if w not in STOP]


def expand(query: str) -> str:
    return re.sub(r"[A-Za-z]+", lambda m: f"{m[0]} ({SYNONYMS[m[0].lower()]})" if m[0].lower() in SYNONYMS else m[0], query)


class BM25:
    def __init__(self, docs: list[str], k1=1.5, b=0.75):
        self.tf = [Counter(tokens(d)) for d in docs]
        self.len = [sum(t.values()) for t in self.tf]
        self.avg = sum(self.len) / len(docs)
        df = Counter(w for t in self.tf for w in t)
        self.idf = {w: math.log(1 + (len(docs) - n + 0.5) / (n + 0.5)) for w, n in df.items()}
        self.k1, self.b = k1, b

    def scores(self, query: str) -> np.ndarray:
        q = tokens(query)
        out = np.zeros(len(self.tf))
        for i, t in enumerate(self.tf):
            norm = self.k1 * (1 - self.b + self.b * self.len[i] / self.avg)
            out[i] = sum(self.idf[w] * t[w] * (self.k1 + 1) / (t[w] + norm) for w in set(q) if w in t)
        return out


class Retriever:
    """`mode`: bm25 | vector | hybrid | rerank (hybrid + reranker, the default)."""

    def __init__(self, chunks: list[dict] | None = None):
        self.chunks = chunks if chunks is not None else corpus.load_chunks()
        self.by_id = {c["id"]: c for c in self.chunks}
        self.texts = [f"{c['source']}. {c['section']}. {c['text']}" for c in self.chunks]
        self.bm25 = BM25(self.texts)

    @cached_property
    def _embedder(self):
        from fastembed import TextEmbedding
        return TextEmbedding(EMBED_MODEL, cache_dir=str(MODEL_CACHE))

    @cached_property
    def _reranker(self):
        from fastembed.rerank.cross_encoder import TextCrossEncoder
        return TextCrossEncoder(RERANK_MODEL, cache_dir=str(MODEL_CACHE))

    @cached_property
    def vectors(self) -> np.ndarray:
        """One vector per chunk, cached on disk by chunk id (ids change when the text does)."""
        path = corpus.DATA.parent / "vectors.npz"
        known = {}
        if path.exists():
            z = np.load(path)
            if str(z["model"]) == EMBED_MODEL:
                known = dict(zip(z["ids"].tolist(), z["vecs"]))
        todo = [i for i, c in enumerate(self.chunks) if c["id"] not in known]
        if todo:
            for i, v in zip(todo, self._embedder.embed([self.texts[i] for i in todo], batch_size=32)):
                known[self.chunks[i]["id"]] = v / np.linalg.norm(v)
            ids = [c["id"] for c in self.chunks]
            path.parent.mkdir(parents=True, exist_ok=True)
            np.savez(path, model=EMBED_MODEL, ids=np.array(ids), vecs=np.stack([known[i] for i in ids]))
        return np.stack([known[c["id"]] for c in self.chunks])

    def _vector_scores(self, query: str) -> np.ndarray:
        q = next(iter(self._embedder.embed([QUERY_PREFIX + query])))
        return self.vectors @ (q / np.linalg.norm(q))

    def search(self, query: str, k: int = 5, mode: str = "rerank") -> list[dict]:
        """Best chunks first. `score` is comparable only within one mode; with `rerank` it is the cross-encoder logit."""
        query, ranked = expand(query), []
        if mode != "vector":
            s = self.bm25.scores(query)
            ranked.append([i for i in np.argsort(-s)[:CANDIDATES] if s[i] > 0])
        if mode != "bm25":
            s = self._vector_scores(query)
            ranked.append(list(np.argsort(-s)[:CANDIDATES]))
        fused = Counter()
        for r in ranked:
            for rank, i in enumerate(r):
                fused[int(i)] += 1 / (RRF_K + rank + 1)
        order = fused.most_common()
        if mode == "rerank" and order:
            ids = [i for i, _ in order[:RERANK]]
            order = sorted(zip(ids, self._reranker.rerank(query, [self.texts[i] for i in ids])), key=lambda x: -x[1])
        return [{**self.chunks[i], "score": round(float(s), 4)} for i, s in order[:k]]
