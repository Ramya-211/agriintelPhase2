"""Controlled ingestion (CLI only; there is deliberately no HTTP endpoint that can index files or URLs).

    python -m app.rag.ingest data/knowledge [--embed]

Idempotent: an unchanged file is skipped; a changed file (same path) replaces its chunks; chunks whose text is unchanged keep their embedding."""
import argparse
import hashlib
import json
import logging
import sys
from pathlib import Path

from ..config import get_settings
from ..db.repositories import knowledge
from . import embed as emb
from .chunk import chunk_document
from .documents import IngestError, parse

log = logging.getLogger("agriintel.rag")
EXTS = {".md", ".txt", ".pdf"}


def _doc_hash(doc, chunks) -> str:
    return hashlib.sha256((json.dumps(doc.meta, sort_keys=True) + "".join(c.content_hash for c in chunks)).encode()).hexdigest()


def ingest_file(path: Path, root: Path | None = None, with_embeddings: bool = False, embed_fn=None) -> dict:
    s = get_settings()
    path = Path(path)
    rel = str(path.relative_to(root)) if root else path.name
    doc = parse(path)
    chunks = chunk_document(doc, s.rag_chunk_chars, s.rag_chunk_overlap_chars)
    if not chunks:
        raise IngestError("No chunks produced")
    h = _doc_hash(doc, chunks)
    existing = knowledge.get_by_path(rel)
    if existing and existing["content_hash"] == h:
        return {"path": rel, "status": "unchanged", "chunks": len(chunks)}
    other = knowledge.get_by_hash(h)
    if other and (not existing or other["id"] != existing["id"]):
        return {"path": rel, "status": "duplicate_of", "document_id": other["id"], "chunks": len(chunks)}

    reuse: dict = {}
    if existing:
        doc_id, status = existing["id"], "updated"
        reuse = knowledge.replace_document(doc_id, doc.meta, h)
    else:
        doc_id, status = knowledge.insert_document(doc.meta, h, rel), "created"

    model = emb.model_name() if with_embeddings else None
    rows = [{"index": c.index, "section": c.section, "page": c.page, "text": c.text, "token_count": c.token_estimate, "content_hash": c.content_hash} for c in chunks]
    embedded = reused = 0
    if with_embeddings:
        need = []
        for r in rows:
            old = reuse.get(r["content_hash"])
            if old and old[0] and old[1] == model:
                r["embedding"], r["embedding_model"] = old[0], old[1]; reused += 1
            else:
                need.append(r)
        if need:
            vecs = (embed_fn or emb.embed)([r["text"] for r in need])
            for r, v in zip(need, vecs):
                r["embedding"], r["embedding_model"] = emb.to_blob(v), model
            embedded = len(need)
    knowledge.add_chunks_v2(doc_id, rows)
    return {"path": rel, "status": status, "document_id": doc_id, "chunks": len(rows), "embedded": embedded, "embeddings_reused": reused}


def ingest_dir(root: Path, with_embeddings: bool = False, embed_fn=None) -> list[dict]:
    root = Path(root)
    results = []
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.suffix.lower() in EXTS:
            try:
                results.append(ingest_file(p, root, with_embeddings, embed_fn))
            except IngestError as e:
                results.append({"path": str(p.relative_to(root)), "status": "rejected", "reason": str(e)})
    return results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Ingest agriculture documents into the Copilot knowledge base")
    ap.add_argument("folder", type=Path)
    ap.add_argument("--embed", action="store_true", help="also create dense embeddings (needs EMBEDDING_* configured)")
    a = ap.parse_args(argv)
    if a.embed and not emb.configured():
        print("ERROR: --embed needs EMBEDDING_PROVIDER=openai_compatible, EMBEDDING_MODEL and EMBEDDING_BASE_URL/EMBEDDING_API_KEY", file=sys.stderr)
        return 2
    res = ingest_dir(a.folder, a.embed)
    for r in res:
        print(json.dumps(r))
    print(json.dumps({"summary": {k: sum(1 for r in res if r["status"] == k) for k in ("created", "updated", "unchanged", "duplicate_of", "rejected")}}))
    return 1 if any(r["status"] == "rejected" for r in res) else 0


if __name__ == "__main__":
    sys.exit(main())
