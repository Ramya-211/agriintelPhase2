"""Retrieval over the ingested corpus.

* mode "bm25"   : Okapi BM25 lexical retrieval. This is keyword retrieval and is labelled as such everywhere; it is never presented as vector search.
* mode "hybrid" : BM25 + dense cosine similarity over stored embeddings, fused with reciprocal-rank fusion. Needs an embedding provider;
                  if the query embedding fails the trace says so and the result is labelled "bm25" (the dense leg did not run).

Relevance gate: a chunk is returned only if it contains at least `rag_min_coverage` of the question's (idf-weighted) content terms (lexical)
or has cosine >= `rag_min_cosine` (dense). `coverage` = idf-weighted share of the question's distinct content terms found in the chunk (terms absent from the whole corpus count against it). It is a transparent
lexical-overlap measure, not a probability."""
import math
import re
import threading
from dataclasses import dataclass, field

import numpy as np

from ..config import get_settings
from ..db.repositories import knowledge
from . import embed as emb

STOP = set("""a an the and or but if then than that this these those of for to in on at by with from as is are was were be been being it its i me my we our you your
what which who whom when where why how do does did can could should would will shall may might must about into over under between during any some such not no nor
so very just also there their them they he she his her tell explain please give show help need want know like get make use using used more most less than""".split())


def stem(w: str) -> str:
    for suf in ("ations", "ation", "ings", "ing", "ies", "es", "ed", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: -len(suf)] + ("y" if suf == "ies" else "")
    return w


def tokenize(text: str) -> list[str]:
    return [stem(w) for w in re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", text.lower()) if w not in STOP and (len(w) > 1 or w.isdigit() or w in {"n", "p", "k"})]


def query_terms(question: str) -> list[str]:
    seen, out = set(), []
    for t in tokenize(question):
        if t not in seen:
            seen.add(t); out.append(t)
    return out


@dataclass
class Hit:
    chunk_id: int
    document_id: int
    title: str
    publisher: str
    source_kind: str
    url: str | None
    published_at: str | None
    section: str | None
    page: int | None
    text: str
    bm25: float
    coverage: float
    cosine: float | None = None


@dataclass
class Retrieval:
    mode: str                     # bm25 | hybrid
    hits: list[Hit] = field(default_factory=list)
    trace: dict = field(default_factory=dict)


class _Index:
    K1, B = 1.5, 0.75

    def __init__(self, rows: list[dict]):
        self.rows = rows
        self.tokens = [tokenize(f"{r['title']} {r['section'] or ''} {r['text']}") for r in rows]
        self.tf = [{} for _ in rows]
        for i, toks in enumerate(self.tokens):
            for t in toks:
                self.tf[i][t] = self.tf[i].get(t, 0) + 1
        self.n = len(rows)
        self.avgdl = (sum(len(t) for t in self.tokens) / self.n) if self.n else 0.0
        self.df: dict[str, int] = {}
        for tf in self.tf:
            for t in tf:
                self.df[t] = self.df.get(t, 0) + 1
        self.emb = None
        if rows and all(r.get("embedding") for r in rows):
            models = {r["embedding_model"] for r in rows}
            if len(models) == 1:
                self.emb = np.vstack([emb.from_blob(r["embedding"]) for r in rows]); self.emb_model = models.pop()
                norms = np.linalg.norm(self.emb, axis=1, keepdims=True); norms[norms == 0] = 1
                self.emb = self.emb / norms

    def bm25(self, terms: list[str], i: int) -> float:
        score, dl = 0.0, len(self.tokens[i]) or 1
        for t in terms:
            f = self.tf[i].get(t, 0)
            if not f:
                continue
            idf = math.log(1 + (self.n - self.df[t] + 0.5) / (self.df[t] + 0.5))
            score += idf * f * (self.K1 + 1) / (f + self.K1 * (1 - self.B + self.B * dl / self.avgdl))
        return score


RELATIVE_FLOOR = 0.4   # BM25 mode: keep chunks scoring at least 40% of the best chunk
_lock = threading.Lock()
_cache: dict = {"version": None, "index": None}


def _index() -> _Index:
    ver = knowledge.corpus_version()
    with _lock:
        if _cache["version"] != ver:
            _cache["index"], _cache["version"] = _Index(knowledge.corpus_chunks()), ver
        return _cache["index"]


def reset_cache():
    with _lock:
        _cache["version"] = _cache["index"] = None


def _shingles(text: str) -> set:
    w = text.lower().split()
    return {" ".join(w[i:i + 4]) for i in range(max(1, len(w) - 3))}


def retrieve(question: str, top_k: int | None = None, topics: list[str] | None = None, embed_query=None) -> Retrieval:
    s = get_settings()
    top_k = top_k or s.rag_top_k
    idx = _index()
    terms = query_terms(question)
    trace: dict = {"backend_requested": s.rag_backend, "query_terms": terms, "corpus_chunks": idx.n, "min_coverage": s.rag_min_coverage, "candidates": []}
    mode = "bm25"
    if idx.n == 0:
        trace["note"] = "The knowledge base is empty."
        return Retrieval(mode, [], trace)
    if not terms:
        trace["note"] = "No content terms in the question (e.g. a greeting); retrieval skipped."
        return Retrieval(mode, [], trace)

    allowed = [i for i, r in enumerate(idx.rows) if not topics or (r["topic"] in topics)]
    lex = {i: idx.bm25(terms, i) for i in allowed}
    idf = {t: math.log(1 + (idx.n - idx.df.get(t, 0) + 0.5) / (idx.df.get(t, 0) + 0.5)) for t in terms}
    total_idf = sum(idf.values()) or 1.0
    cov = {i: sum(idf[t] for t in terms if t in idx.tf[i]) / total_idf for i in allowed}

    cos: dict[int, float] = {}
    if s.rag_backend == "hybrid":
        if idx.emb is None:
            trace["dense_error"] = "Stored chunk embeddings are missing or from mixed models; run ingestion with --embed."
        else:
            try:
                q = (embed_query or (lambda t: emb.embed([t])[0]))(question)
                if emb.model_name() != idx.emb_model:
                    raise emb.EmbeddingError("Configured embedding model differs from the one used to index the corpus")
                q = q / (np.linalg.norm(q) or 1)
                sims = idx.emb @ q
                cos = {i: float(sims[i]) for i in allowed}
                mode = "hybrid"
            except emb.EmbeddingError as e:
                trace["dense_error"] = str(e)

    lex_rank = {i: r for r, i in enumerate(sorted(allowed, key=lambda i: -lex[i]))}
    dense_rank = {i: r for r, i in enumerate(sorted(cos, key=lambda i: -cos[i]))} if cos else {}
    def fused(i):  # reciprocal-rank fusion, k=60
        return 1 / (60 + lex_rank[i]) + (1 / (60 + dense_rank[i]) if cos else 0)

    ok = [i for i in allowed if (lex[i] > 0 and cov[i] >= s.rag_min_coverage) or (cos and cos[i] >= s.rag_min_cosine)]
    ranked = sorted(ok, key=lambda i: -fused(i)) if mode == "hybrid" else sorted(ok, key=lambda i: (-lex[i], -cov[i]))
    if ranked and mode == "bm25":
        best = lex[ranked[0]]
        ranked = [i for i in ranked if lex[i] >= RELATIVE_FLOOR * best]   # a chunk far weaker than the best match is noise, not evidence
    for i in sorted(allowed, key=lambda i: -lex[i])[:12]:
        trace["candidates"].append({"chunk_id": idx.rows[i]["id"], "doc": idx.rows[i]["title"], "bm25": round(lex[i], 3), "coverage": round(cov[i], 2),
                                    "cosine": round(cos[i], 3) if cos else None, "passed_gate": i in ok})

    picked, per_doc, seen_hash, seen_sh = [], {}, set(), []
    for i in ranked:
        r = idx.rows[i]
        if r["content_hash"] in seen_hash or per_doc.get(r["document_id"], 0) >= s.rag_max_chunks_per_document:
            continue
        sh = _shingles(r["text"])
        if any(len(sh & o) / max(1, len(sh | o)) > 0.6 for o in seen_sh):   # near-duplicate of something already chosen
            continue
        picked.append(i); seen_hash.add(r["content_hash"]); seen_sh.append(sh); per_doc[r["document_id"]] = per_doc.get(r["document_id"], 0) + 1
        if len(picked) >= top_k:
            break
    hits = [Hit(idx.rows[i]["id"], idx.rows[i]["document_id"], idx.rows[i]["title"], idx.rows[i]["publisher"], idx.rows[i]["source_kind"], idx.rows[i]["url"],
                str(idx.rows[i]["published_at"]) if idx.rows[i]["published_at"] else None, idx.rows[i]["section"], idx.rows[i]["page"], idx.rows[i]["text"],
                round(lex[i], 3), round(cov[i], 2), round(cos[i], 3) if cos else None) for i in picked]
    trace.update({"mode": mode, "returned": len(hits), "passed_gate": len(ok)})
    return Retrieval(mode, hits, trace)
