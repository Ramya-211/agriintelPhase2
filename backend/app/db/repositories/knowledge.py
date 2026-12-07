from .. import pool


def add_document(title, publisher, content_hash, topic=None, url=None, licence=None, review_status="curated_unreviewed") -> tuple[int, bool]:
    """Idempotent by content hash. Returns (document_id, created)."""
    existing = pool.fetch_one("SELECT id FROM knowledge_documents WHERE content_hash = %s", (content_hash,))
    if existing:
        return existing["id"], False
    new_id, _ = pool.execute(
        "INSERT INTO knowledge_documents (title, publisher, topic, url, licence, review_status, content_hash) VALUES (%s,%s,%s,%s,%s,%s,%s)",
        (title, publisher, topic, url, licence, review_status, content_hash))
    return new_id, True


def add_chunks(document_id, chunks: list[dict]) -> int:
    """chunks: [{index, section, text, token_count, embedding(bytes|None), embedding_model}]"""
    with pool.connection() as conn:
        for c in chunks:
            pool.execute(
                "INSERT INTO knowledge_chunks (document_id, chunk_index, section, text, token_count, embedding, embedding_model) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (document_id, c["index"], c.get("section"), c["text"], c["token_count"], c.get("embedding"), c.get("embedding_model")), conn=conn)
    return len(chunks)


def all_chunks():
    return pool.fetch_all(
        "SELECT k.id, k.document_id, k.chunk_index, k.section, k.text, k.token_count, k.embedding, k.embedding_model, "
        "d.title, d.publisher, d.topic, d.url, d.licence, d.review_status "
        "FROM knowledge_chunks k JOIN knowledge_documents d ON d.id = k.document_id ORDER BY k.document_id, k.chunk_index")


def stats():
    return pool.fetch_one("SELECT (SELECT COUNT(*) FROM knowledge_documents) AS documents, (SELECT COUNT(*) FROM knowledge_chunks) AS chunks")


# ---- Phase 8 additions -------------------------------------------------------------------------
def get_by_path(source_path):
    return pool.fetch_one("SELECT * FROM knowledge_documents WHERE source_path = %s", (source_path,))


def get_by_hash(content_hash):
    return pool.fetch_one("SELECT * FROM knowledge_documents WHERE content_hash = %s", (content_hash,))


def insert_document(meta: dict, content_hash: str, source_path: str) -> int:
    new_id, _ = pool.execute(
        "INSERT INTO knowledge_documents (title, publisher, topic, url, licence, review_status, content_hash, source_kind, source_path, published_at, tags) "
        "VALUES (%s,%s,%s,%s,%s,'curated_unreviewed',%s,%s,%s,%s,%s)",
        (meta["title"], meta["publisher"], meta.get("topic"), meta.get("url"), meta["licence"], content_hash, meta["source_kind"], source_path,
         meta.get("published_at"), meta.get("tags")))
    return new_id


def replace_document(doc_id: int, meta: dict, content_hash: str) -> dict[str, tuple]:
    """Update metadata + drop old chunks in one transaction; returns {chunk_hash: (embedding, embedding_model)} so unchanged text keeps its embedding."""
    with pool.connection() as conn:
        old = {r["content_hash"]: (r["embedding"], r["embedding_model"]) for r in pool.fetch_all(
            "SELECT content_hash, embedding, embedding_model FROM knowledge_chunks WHERE document_id = %s AND content_hash IS NOT NULL", (doc_id,), conn=conn)}
        pool.execute("DELETE FROM knowledge_chunks WHERE document_id = %s", (doc_id,), conn=conn)
        pool.execute("UPDATE knowledge_documents SET title=%s, publisher=%s, topic=%s, url=%s, licence=%s, content_hash=%s, source_kind=%s, published_at=%s, tags=%s WHERE id=%s",
                     (meta["title"], meta["publisher"], meta.get("topic"), meta.get("url"), meta["licence"], content_hash, meta["source_kind"], meta.get("published_at"), meta.get("tags"), doc_id), conn=conn)
    return old


def add_chunks_v2(document_id, chunks: list[dict]) -> int:
    with pool.connection() as conn:
        for c in chunks:
            pool.execute(
                "INSERT INTO knowledge_chunks (document_id, chunk_index, section, text, token_count, embedding, embedding_model, content_hash, page) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (document_id, c["index"], c.get("section"), c["text"], c["token_count"], c.get("embedding"), c.get("embedding_model"), c["content_hash"], c.get("page")), conn=conn)
    return len(chunks)


def corpus_chunks():
    return pool.fetch_all(
        "SELECT k.id, k.document_id, k.chunk_index, k.section, k.page, k.text, k.content_hash, k.embedding, k.embedding_model, "
        "d.title, d.publisher, d.topic, d.url, d.licence, d.source_kind, d.published_at, d.tags, d.review_status, d.source_path "
        "FROM knowledge_chunks k JOIN knowledge_documents d ON d.id = k.document_id ORDER BY k.document_id, k.chunk_index")


def corpus_version() -> tuple:
    r = pool.fetch_one("SELECT COUNT(*) AS n, COALESCE(MAX(k.id),0) AS m, COALESCE(SUM(k.embedding IS NOT NULL),0) AS e, "
                       "COALESCE(MAX(d.updated_at), '1970-01-01') AS u FROM knowledge_chunks k RIGHT JOIN knowledge_documents d ON d.id = k.document_id")
    return (r["n"], r["m"], int(r["e"]), str(r["u"]))


def list_documents():
    return pool.fetch_all(
        "SELECT d.id, d.title, d.publisher, d.source_kind, d.licence, d.review_status, d.url, d.published_at, d.topic, d.ingested_at, d.updated_at, "
        "(SELECT COUNT(*) FROM knowledge_chunks k WHERE k.document_id = d.id) AS chunks, "
        "(SELECT COUNT(*) FROM knowledge_chunks k WHERE k.document_id = d.id AND k.embedding IS NOT NULL) AS embedded_chunks "
        "FROM knowledge_documents d ORDER BY d.id")
