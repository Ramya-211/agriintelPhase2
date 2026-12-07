from .. import pool


def create_conversation(user_id, title="New conversation", farm_id=None) -> int:
    new_id, _ = pool.execute("INSERT INTO chat_conversations (user_id, farm_id, title) VALUES (%s, %s, %s)", (user_id, farm_id, title[:160]))
    return new_id


def list_conversations(user_id, limit=50):
    return pool.fetch_all("SELECT id, title, created_at, updated_at FROM chat_conversations WHERE user_id = %s ORDER BY updated_at DESC, id DESC LIMIT %s", (user_id, int(limit)))


def get_conversation(user_id, conv_id):
    return pool.fetch_one("SELECT * FROM chat_conversations WHERE id = %s AND user_id = %s", (conv_id, user_id))


def rename(user_id, conv_id, title):
    pool.execute("UPDATE chat_conversations SET title = %s WHERE id = %s AND user_id = %s", (title[:160], conv_id, user_id))


def delete_conversation(user_id, conv_id) -> bool:
    _, n = pool.execute("DELETE FROM chat_conversations WHERE id = %s AND user_id = %s", (conv_id, user_id))
    return n > 0


def add_message(conv_id, role, content, status="complete", intents=None, context_used=None, sources=None) -> int:
    with pool.connection() as conn:
        mid, _ = pool.execute(
            "INSERT INTO chat_messages (conversation_id, role, content, status, intents_json, context_used_json, sources_json) VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (conv_id, role, content, status, pool.jdump(intents), pool.jdump(context_used), pool.jdump(sources)), conn=conn)
        pool.execute("UPDATE chat_conversations SET updated_at = UTC_TIMESTAMP() WHERE id = %s", (conv_id,), conn=conn)
    return mid


def messages(user_id, conv_id):
    """Ownership is enforced by joining through the conversation."""
    rows = pool.fetch_all(
        "SELECT m.* FROM chat_messages m JOIN chat_conversations c ON c.id = m.conversation_id "
        "WHERE m.conversation_id = %s AND c.user_id = %s ORDER BY m.id", (conv_id, user_id))
    for r in rows:
        for k in ("intents_json", "context_used_json", "sources_json"):
            r[k] = pool.jload(r[k])
    return rows


# ---- Phase 8 additions -------------------------------------------------------------------------
def count_conversations(user_id) -> int:
    return int(pool.fetch_one("SELECT COUNT(*) AS n FROM chat_conversations WHERE user_id = %s", (user_id,))["n"])


def list_with_preview(user_id, limit=50):
    return pool.fetch_all(
        "SELECT c.id, c.title, c.created_at, c.updated_at, (SELECT COUNT(*) FROM chat_messages m WHERE m.conversation_id = c.id) AS message_count "
        "FROM chat_conversations c WHERE c.user_id = %s ORDER BY c.updated_at DESC, c.id DESC LIMIT %s", (user_id, int(limit)))


def find_user_message(conv_id, client_message_id):
    return pool.fetch_one("SELECT * FROM chat_messages WHERE conversation_id = %s AND client_message_id = %s AND role = 'user'", (conv_id, client_message_id))


def reply_for(user_message_id):
    r = pool.fetch_one("SELECT * FROM chat_messages WHERE reply_to_id = %s", (user_message_id,))
    return _load(r)


def add_user_message(conv_id, content, client_message_id) -> int:
    """Idempotent per (conversation, client_message_id): a retry returns the existing row instead of inserting a duplicate."""
    from mysql.connector import errors, errorcode
    try:
        with pool.connection() as conn:
            mid, _ = pool.execute("INSERT INTO chat_messages (conversation_id, role, content, status, client_message_id) VALUES (%s,'user',%s,'complete',%s)",
                                  (conv_id, content, client_message_id), conn=conn)
            pool.execute("UPDATE chat_conversations SET updated_at = UTC_TIMESTAMP() WHERE id = %s", (conv_id,), conn=conn)
        return mid
    except errors.IntegrityError as e:
        if e.errno != errorcode.ER_DUP_ENTRY:
            raise
        return find_user_message(conv_id, client_message_id)["id"]


def add_assistant_message(conv_id, reply_to_id, content, *, intents, context_used, sources, provider, model, latency_ms, input_tokens, output_tokens, grounding, evidence_status):
    """Returns the new id, or None if this user message already has a reply (concurrent duplicate)."""
    from mysql.connector import errors, errorcode
    try:
        with pool.connection() as conn:
            mid, _ = pool.execute(
                "INSERT INTO chat_messages (conversation_id, role, content, status, reply_to_id, intents_json, context_used_json, sources_json, provider, model, latency_ms, "
                "input_tokens, output_tokens, grounding, evidence_status) VALUES (%s,'assistant',%s,'complete',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (conv_id, content, reply_to_id, pool.jdump(intents), pool.jdump(context_used), pool.jdump(sources), provider, model, latency_ms, input_tokens, output_tokens,
                 grounding, evidence_status), conn=conn)
            pool.execute("UPDATE chat_conversations SET updated_at = UTC_TIMESTAMP() WHERE id = %s", (conv_id,), conn=conn)
        return mid
    except errors.IntegrityError as e:
        if e.errno != errorcode.ER_DUP_ENTRY:
            raise
        return None


def get_message(user_id, conv_id, message_id):
    r = pool.fetch_one("SELECT m.* FROM chat_messages m JOIN chat_conversations c ON c.id = m.conversation_id WHERE m.id = %s AND m.conversation_id = %s AND c.user_id = %s",
                       (message_id, conv_id, user_id))
    return _load(r)


def _load(r):
    if r:
        for k in ("intents_json", "context_used_json", "sources_json"):
            r[k] = pool.jload(r[k])
    return r


def recent_for_prompt(conv_id, limit):
    rows = pool.fetch_all("SELECT id, role, content FROM chat_messages WHERE conversation_id = %s AND status = 'complete' ORDER BY id DESC LIMIT %s", (conv_id, int(limit)))
    return list(reversed(rows))


def set_title_if_default(user_id, conv_id, title):
    pool.execute("UPDATE chat_conversations SET title = %s WHERE id = %s AND user_id = %s AND title = 'New conversation'", (title[:160], conv_id, user_id))
