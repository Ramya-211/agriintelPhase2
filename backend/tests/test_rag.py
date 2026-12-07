"""Retrieval pipeline tests (parsing, chunking, ingestion, retrieval). Embedding calls are MOCKED with deterministic vectors."""
import json

import numpy as np
import pytest

from app.config import get_settings
from app.db import pool
from app.db.repositories import knowledge
from app.rag import chunk as chunker, documents, embed, ingest, retrieve
from tests.copilot_helpers import NOW_MD, ingest_text_doc, write_doc

LONG = ("Sorghum is a cereal grown in dry regions because its roots reach deep water. " * 12 + "\n\n") * 4
BODY_A = "## Rotation\n" + "Crop rotation alternates cereals with legumes so that nitrogen fixation by legume roots benefits the next cereal crop. " * 6 + "\n\n## Pests\n" + "Rotation breaks the cycle of soil borne pests and diseases of cereals. " * 6


@pytest.fixture(autouse=True)
def fresh_cache():
    retrieve.reset_cache(); yield; retrieve.reset_cache()


def test_parse_markdown_metadata_and_sections(tmp_path):
    write_doc(tmp_path, "a.md", "Rotation", BODY_A)
    d = documents.parse(tmp_path / "a.md")
    assert d.meta["title"] == "Rotation" and d.meta["source_kind"] == "authored" and d.meta["url"] is None and d.meta["published_at"] is None
    assert [s.heading for s in d.sections] == ["Rotation", "Pests"]


@pytest.mark.parametrize("front,msg", [
    ("title: T\npublisher: P\nsource_kind: authored", "licence"),
    ("title: T\npublisher: P\nsource_kind: bogus\nlicence: L", "source_kind"),
    ("title: T\npublisher: P\nsource_kind: authored\nlicence: L\nurl: javascript:alert(1)", "url"),
    ("title: T\npublisher: P\nsource_kind: authored\nlicence: L\npublished_at: 31/12/2020", "published_at"),
    ("title: T\npublisher: P\nsource_kind: published\nlicence: L", "traced"),
])
def test_invalid_metadata_rejected(tmp_path, front, msg):
    (tmp_path / "x.md").write_text(f"---\n{front}\n---\n# H\n{LONG}", encoding="utf-8")
    with pytest.raises(documents.IngestError, match=msg):
        documents.parse(tmp_path / "x.md")


def test_no_front_matter_unsupported_and_empty(tmp_path):
    (tmp_path / "n.md").write_text(LONG)
    with pytest.raises(documents.IngestError, match="front-matter"):
        documents.parse(tmp_path / "n.md")
    (tmp_path / "x.docx").write_bytes(b"PK")
    with pytest.raises(documents.IngestError, match="Unsupported"):
        documents.parse(tmp_path / "x.docx")
    (tmp_path / "e.md").write_text("---\ntitle: T\npublisher: P\nsource_kind: authored\nlicence: L\n---\n# H\ntiny")
    with pytest.raises(documents.IngestError, match="too little"):
        documents.parse(tmp_path / "e.md")


def test_corrupted_pdf_and_missing_sidecar(tmp_path):
    (tmp_path / "bad.pdf").write_bytes(b"%PDF-1.4 not really a pdf")
    with pytest.raises(documents.IngestError, match="sidecar"):
        documents.parse(tmp_path / "bad.pdf")
    (tmp_path / "bad.pdf.meta.json").write_text(json.dumps({"title": "T", "publisher": "P", "source_kind": "authored", "licence": "L"}))
    with pytest.raises(documents.IngestError, match="could not be parsed"):
        documents.parse(tmp_path / "bad.pdf")


def test_chunking_respects_headings_size_overlap_and_dedup(tmp_path):
    write_doc(tmp_path, "a.md", "Rotation", BODY_A + "\n\n## Pests\n" + "Rotation breaks the cycle of soil borne pests and diseases of cereals. " * 6)
    d = documents.parse(tmp_path / "a.md")
    cs = chunker.chunk_document(d, size=400, overlap=60)
    assert len(cs) >= 4 and all(len(c.text) <= 400 + 80 for c in cs)
    assert {c.section for c in cs} == {"Rotation", "Pests"}                      # sections never merged
    assert len({c.content_hash for c in cs}) == len(cs)                            # exact duplicates removed
    assert [c.index for c in cs] == list(range(len(cs)))
    with pytest.raises(ValueError):
        chunker.chunk_document(d, size=100, overlap=10)


def test_ingest_create_unchanged_duplicate_update(tmp_path):
    assert ingest_text_doc(tmp_path, "a.md", "Rotation", BODY_A)["status"] == "created"
    assert ingest.ingest_file(tmp_path / "a.md", tmp_path)["status"] == "unchanged"
    write_doc(tmp_path, "copy.md", "Rotation", BODY_A)                           # same content, different path
    assert ingest.ingest_file(tmp_path / "copy.md", tmp_path)["status"] == "duplicate_of"
    n = pool.fetch_one("SELECT COUNT(*) n FROM knowledge_documents")["n"]
    assert n == 1
    write_doc(tmp_path, "a.md", "Rotation", BODY_A + "\n\n## New\nAdded paragraph about cover crops and green manure improving soil structure over time. " * 3)
    r = ingest.ingest_file(tmp_path / "a.md", tmp_path)
    assert r["status"] == "updated"
    assert pool.fetch_one("SELECT COUNT(*) n FROM knowledge_documents")["n"] == 1
    assert pool.fetch_one("SELECT COUNT(*) n FROM knowledge_chunks WHERE text LIKE '%cover crops%'")["n"] >= 1


def test_reindex_reuses_unchanged_embeddings(tmp_path, monkeypatch):
    s = get_settings()
    for k, v in {"embedding_provider": "openai_compatible", "embedding_model": "m1", "embedding_base_url": "http://x"}.items():
        monkeypatch.setattr(s, k, v)
    calls = []
    def fake_embed(texts):
        calls.append(len(texts)); return [np.ones(4, dtype=np.float32) * (i + 1) for i, _ in enumerate(texts)]
    write_doc(tmp_path, "a.md", "Rotation", BODY_A)
    r1 = ingest.ingest_file(tmp_path / "a.md", tmp_path, True, fake_embed)
    assert r1["embedded"] == r1["chunks"] and r1["embeddings_reused"] == 0
    write_doc(tmp_path, "a.md", "Rotation", BODY_A + "\n\n## Tail\n" + "A brand new closing section on irrigation scheduling for cereals and pulses. " * 4)
    r2 = ingest.ingest_file(tmp_path / "a.md", tmp_path, True, fake_embed)
    assert r2["status"] == "updated" and r2["embeddings_reused"] >= 1 and r2["embedded"] < r2["chunks"]
    assert len(calls) == 2 and calls[1] == r2["embedded"]


def test_ingest_dir_reports_rejections(tmp_path):
    write_doc(tmp_path, "ok.md", "Rotation", BODY_A)
    (tmp_path / "bad.md").write_text("no front matter here " * 30)
    (tmp_path / "ignore.exe").write_bytes(b"MZ")
    res = {r["path"]: r["status"] for r in ingest.ingest_dir(tmp_path)}
    assert res == {"bad.md": "rejected", "ok.md": "created"}


def test_empty_index_and_stopword_only_query():
    r = retrieve.retrieve("explain crop rotation")
    assert r.hits == [] and "empty" in r.trace["note"]
    r2 = retrieve.retrieve("hello")
    assert r2.hits == []


def test_retrieval_relevance_filtering_dedup_and_caps(tmp_path):
    ingest_text_doc(tmp_path, "rot.md", "Crop rotation", BODY_A, "agronomy")
    ingest_text_doc(tmp_path, "sorghum.md", "Sorghum notes", "## Dryland\n" + LONG, "crops")
    r = retrieve.retrieve("how does crop rotation help legumes fix nitrogen for cereals")
    assert r.hits and r.hits[0].title == "Crop rotation" and r.mode == "bm25"
    assert len({h.chunk_id for h in r.hits}) == len(r.hits)
    assert sum(1 for h in r.hits if h.document_id == r.hits[0].document_id) <= get_settings().rag_max_chunks_per_document
    assert all(h.coverage >= get_settings().rag_min_coverage for h in r.hits)
    assert retrieve.retrieve("what is the capital of France").hits == []         # unsupported question → nothing returned
    assert [h.title for h in retrieve.retrieve("sorghum deep roots dry regions").hits][:1] == ["Sorghum notes"]
    assert retrieve.retrieve("crop rotation legumes", topics=["crops"]).hits == []   # metadata filter


def test_near_duplicate_chunks_are_reduced(tmp_path):
    para = "Mulching with straw keeps soil moisture and moderates soil temperature during dry spells in the season. "
    ingest_text_doc(tmp_path, "m1.md", "Mulch one", "## A\n" + para * 5)
    ingest_text_doc(tmp_path, "m2.md", "Mulch two", "## A\n" + para * 5 + " Slightly different ending sentence about weeds. ")
    hits = retrieve.retrieve("mulching straw soil moisture").hits
    assert len(hits) == 1


def test_hybrid_uses_dense_when_available_and_labels_mode(tmp_path, monkeypatch):
    s = get_settings()
    for k, v in {"embedding_provider": "openai_compatible", "embedding_model": "m1", "embedding_base_url": "http://x", "rag_backend": "hybrid"}.items():
        monkeypatch.setattr(s, k, v)
    vec = lambda t: np.array([1.0, 0.0, 0.0], dtype=np.float32) if "rotation" in t.lower() else np.array([0.0, 1.0, 0.0], dtype=np.float32)
    write_doc(tmp_path, "rot.md", "Crop rotation", BODY_A); write_doc(tmp_path, "s.md", "Sorghum notes", "## D\n" + LONG)
    ingest.ingest_dir(tmp_path, True, lambda texts: [vec(t) for t in texts])
    r = retrieve.retrieve("sequence of different plantings across seasons", embed_query=lambda q: np.array([1.0, 0.0, 0.0], dtype=np.float32))
    assert r.mode == "hybrid" and r.hits and r.hits[0].title == "Crop rotation" and r.hits[0].cosine > 0.9   # no shared words, found by embedding


def test_hybrid_dense_failure_is_reported_not_hidden(tmp_path, monkeypatch):
    s = get_settings()
    for k, v in {"embedding_provider": "openai_compatible", "embedding_model": "m1", "embedding_base_url": "http://x", "rag_backend": "hybrid"}.items():
        monkeypatch.setattr(s, k, v)
    write_doc(tmp_path, "rot.md", "Crop rotation", BODY_A)
    ingest.ingest_dir(tmp_path, True, lambda texts: [np.ones(3, dtype=np.float32) for _ in texts])
    def boom(q): raise embed.EmbeddingError("provider down")
    r = retrieve.retrieve("crop rotation legumes", embed_query=boom)
    assert r.mode == "bm25" and r.trace["dense_error"] == "provider down" and r.hits


def test_hybrid_without_embeddings_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "rag_backend", "hybrid")
    ingest_text_doc(tmp_path, "rot.md", "Crop rotation", BODY_A)
    r = retrieve.retrieve("crop rotation legumes")
    assert r.mode == "bm25" and "--embed" in r.trace["dense_error"]


def test_embedding_client_errors_are_explicit(monkeypatch):
    import httpx
    s = get_settings()
    with pytest.raises(embed.EmbeddingError, match="not configured"):
        embed.embed(["x"])
    for k, v in {"embedding_provider": "openai_compatible", "embedding_model": "m", "embedding_base_url": "http://emb.test"}.items():
        monkeypatch.setattr(s, k, v)
    ok = httpx.MockTransport(lambda r: httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.1, 0.2]}]}))
    assert embed.embed(["x"], transport=ok)[0].shape == (2,)
    assert pytest.raises(embed.EmbeddingError, embed.embed, ["x"], transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    assert pytest.raises(embed.EmbeddingError, embed.embed, ["x", "y"], transport=ok)     # wrong count
