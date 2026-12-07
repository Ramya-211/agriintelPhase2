from mysql.connector import errors, errorcode
from .. import pool

RANK = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
SUPPRESS_HOURS = 24  # a manually resolved alert is not re-created for this long unless it gets more severe

# ORDER BY clauses come from this whitelist only; user input selects a key, never SQL text.
SORTS = {
    "newest": "created_at DESC, id DESC",
    "oldest": "created_at ASC, id ASC",
    "priority": "FIELD(priority,'critical','high','medium','low','info'), created_at DESC, id DESC",
}


def upsert_open(farm_id, category, priority, title, what, why, action, dedupe_key,
                source_run_id=None, source_weather_id=None, is_demo=False) -> tuple[int, bool]:
    """Create an alert unless an OPEN one with the same dedupe_key exists. Returns (id, created)."""
    try:
        new_id, _ = pool.execute(
            "INSERT INTO alerts (farm_id, category, priority, title, what_text, why_text, action_text, dedupe_key, source_run_id, source_weather_id, is_demo) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (farm_id, category, priority, title, what, why, action, dedupe_key, source_run_id, source_weather_id, int(is_demo)))
        return new_id, True
    except errors.IntegrityError as e:
        if e.errno != errorcode.ER_DUP_ENTRY:
            raise
        row = pool.fetch_one("SELECT id FROM alerts WHERE farm_id = %s AND open_key = %s", (farm_id, dedupe_key))
        return row["id"], False


def list_for_farm(farm_id, category=None, priority=None, unread=None, resolved=False, sort="priority", limit=100, offset=0) -> list[dict]:
    if sort not in SORTS:
        raise ValueError(f"Unknown sort: {sort}")
    where, params = ["farm_id = %s"], [farm_id]
    where.append("resolved_at IS NOT NULL" if resolved else "resolved_at IS NULL")
    if category:
        where.append("category = %s"); params.append(category)
    if priority:
        where.append("priority = %s"); params.append(priority)
    if unread is True:
        where.append("read_at IS NULL")
    elif unread is False:
        where.append("read_at IS NOT NULL")
    return pool.fetch_all(
        f"SELECT * FROM alerts WHERE {' AND '.join(where)} ORDER BY {SORTS[sort]} LIMIT %s OFFSET %s",
        (*params, int(limit), int(offset)))


def get(farm_id, alert_id):
    return pool.fetch_one("SELECT * FROM alerts WHERE id = %s AND farm_id = %s", (alert_id, farm_id))


def mark_read(farm_id, alert_id) -> bool:
    _, n = pool.execute("UPDATE alerts SET read_at = COALESCE(read_at, UTC_TIMESTAMP()) WHERE id = %s AND farm_id = %s", (alert_id, farm_id))
    return get(farm_id, alert_id) is not None


def resolve(farm_id, alert_id) -> bool:
    pool.execute("UPDATE alerts SET resolved_at = COALESCE(resolved_at, UTC_TIMESTAMP()), read_at = COALESCE(read_at, UTC_TIMESTAMP()) WHERE id = %s AND farm_id = %s", (alert_id, farm_id))
    return get(farm_id, alert_id) is not None


def resolve_by_key(farm_id, dedupe_key) -> int:
    """Used by the rules engine when a condition clears."""
    _, n = pool.execute("UPDATE alerts SET resolved_at = UTC_TIMESTAMP() WHERE farm_id = %s AND open_key = %s", (farm_id, dedupe_key))
    return n


def counts(farm_id) -> dict:
    rows = pool.fetch_all("SELECT priority, COUNT(*) AS n, SUM(read_at IS NULL) AS unread FROM alerts WHERE farm_id = %s AND resolved_at IS NULL GROUP BY priority", (farm_id,))
    by = {r["priority"]: int(r["n"]) for r in rows}
    return {"open": sum(by.values()), "unread": int(sum(r["unread"] or 0 for r in rows)), "by_priority": by}


# ───────── Phase 6: evidence, audit trail, filtering ─────────
def _clean(row):
    if row:
        row["evidence_json"] = pool.jload(row.get("evidence_json"))
    return row


def _event(conn, alert_id, event, detail=None):
    pool.execute("INSERT INTO alert_events (alert_id, event, detail_json) VALUES (%s,%s,%s)", (alert_id, event, pool.jdump(detail)), conn=conn)


def _same_content(row, spec) -> bool:
    old = pool.jload(row.get("evidence_json")) or {}
    return (row["priority"], row["title"], row["what_text"], row["why_text"], row["action_text"], old.get("evidence")) == \
           (spec["priority"], spec["title"], spec["what"], spec["why"], spec["action"], (spec["evidence"] or {}).get("evidence"))


def sync_open(farm_id, spec: dict, source_run_id=None, source_weather_id=None, is_demo=False) -> tuple[int | None, str]:
    """Create / update the single open alert for spec['dedupe_key'] in one transaction.
    Returns (id, outcome) with outcome in created | updated | escalated | unchanged | suppressed."""
    key = spec["dedupe_key"]
    with pool.connection() as conn:
        row = pool.fetch_one("SELECT * FROM alerts WHERE farm_id = %s AND open_key = %s FOR UPDATE", (farm_id, key), conn=conn)
        if row is None:
            prev = pool.fetch_one(
                "SELECT priority FROM alerts WHERE farm_id = %s AND dedupe_key = %s AND resolved_reason = 'user' "
                "AND resolved_at > DATE_SUB(UTC_TIMESTAMP(), INTERVAL %s HOUR) ORDER BY resolved_at DESC LIMIT 1", (farm_id, key, SUPPRESS_HOURS), conn=conn)
            if prev and RANK[spec["priority"]] <= RANK[prev["priority"]]:
                return None, "suppressed"
            new_id, _ = pool.execute(
                "INSERT INTO alerts (farm_id, category, priority, title, what_text, why_text, action_text, dedupe_key, source_run_id, source_weather_id, "
                "is_demo, rule_id, evidence_json) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (farm_id, spec["category"], spec["priority"], spec["title"], spec["what"], spec["why"], spec["action"], key, source_run_id,
                 source_weather_id, int(is_demo), spec["rule_id"], pool.jdump(spec["evidence"])), conn=conn)
            _event(conn, new_id, "created", {"priority": spec["priority"]})
            return new_id, "created"
        if _same_content(row, spec):
            # same condition: just point at the newest confirming source, without noise in the audit trail
            pool.execute("UPDATE alerts SET source_run_id = %s, source_weather_id = %s, evidence_json = %s WHERE id = %s",
                         (source_run_id, source_weather_id, pool.jdump(spec["evidence"]), row["id"]), conn=conn)
            return row["id"], "unchanged"
        escalated = RANK[spec["priority"]] > RANK[row["priority"]]
        pool.execute(
            "UPDATE alerts SET priority=%s, title=%s, what_text=%s, why_text=%s, action_text=%s, evidence_json=%s, source_run_id=%s, source_weather_id=%s, "
            "updated_at=UTC_TIMESTAMP(), read_at = IF(%s, NULL, read_at) WHERE id = %s",
            (spec["priority"], spec["title"], spec["what"], spec["why"], spec["action"], pool.jdump(spec["evidence"]), source_run_id, source_weather_id,
             int(escalated), row["id"]), conn=conn)
        _event(conn, row["id"], "escalated" if escalated else "updated", {"from": row["priority"], "to": spec["priority"]})
        return row["id"], "escalated" if escalated else "updated"


def open_keys(farm_id, prefix) -> list[str]:
    rows = pool.fetch_all("SELECT dedupe_key FROM alerts WHERE farm_id = %s AND resolved_at IS NULL AND dedupe_key LIKE %s", (farm_id, prefix.replace("%", "") + "%"))
    return [r["dedupe_key"] for r in rows]


def auto_resolve(farm_id, dedupe_key, detail=None) -> bool:
    """The condition no longer holds (checked against fresh data): close the open alert and record why."""
    with pool.connection() as conn:
        row = pool.fetch_one("SELECT id FROM alerts WHERE farm_id = %s AND open_key = %s FOR UPDATE", (farm_id, dedupe_key), conn=conn)
        if not row:
            return False
        pool.execute("UPDATE alerts SET resolved_at = UTC_TIMESTAMP(), resolved_reason = 'auto' WHERE id = %s", (row["id"],), conn=conn)
        _event(conn, row["id"], "resolved", {"reason": "condition_cleared", **(detail or {})})
        return True


def read_alert(farm_id, alert_id):
    with pool.connection() as conn:
        row = pool.fetch_one("SELECT id, read_at FROM alerts WHERE id = %s AND farm_id = %s FOR UPDATE", (alert_id, farm_id), conn=conn)
        if not row:
            return None
        if row["read_at"] is None:
            pool.execute("UPDATE alerts SET read_at = UTC_TIMESTAMP() WHERE id = %s", (alert_id,), conn=conn)
            _event(conn, alert_id, "read")
    return get_full(farm_id, alert_id)


def resolve_alert(farm_id, alert_id):
    with pool.connection() as conn:
        row = pool.fetch_one("SELECT id, resolved_at FROM alerts WHERE id = %s AND farm_id = %s FOR UPDATE", (alert_id, farm_id), conn=conn)
        if not row:
            return None
        if row["resolved_at"] is None:
            pool.execute("UPDATE alerts SET resolved_at = UTC_TIMESTAMP(), read_at = COALESCE(read_at, UTC_TIMESTAMP()), resolved_reason = 'user' WHERE id = %s", (alert_id,), conn=conn)
            _event(conn, alert_id, "resolved", {"reason": "user"})
    return get_full(farm_id, alert_id)


def get_full(farm_id, alert_id):
    return _clean(pool.fetch_one("SELECT * FROM alerts WHERE id = %s AND farm_id = %s", (alert_id, farm_id)))


def events(farm_id, alert_id) -> list[dict]:
    rows = pool.fetch_all("SELECT e.id, e.event, e.detail_json, e.created_at FROM alert_events e JOIN alerts a ON a.id = e.alert_id "
                          "WHERE e.alert_id = %s AND a.farm_id = %s ORDER BY e.created_at, e.id", (alert_id, farm_id))
    for r in rows:
        r["detail_json"] = pool.jload(r["detail_json"])
    return rows


def _filters(farm_id, state, category, priority, unread):
    where, params = ["farm_id = %s"], [farm_id]
    if state == "open": where.append("resolved_at IS NULL")
    elif state == "resolved": where.append("resolved_at IS NOT NULL")
    if category: where.append("category = %s"); params.append(category)
    if priority: where.append("priority = %s"); params.append(priority)
    if unread is True: where.append("read_at IS NULL")
    elif unread is False: where.append("read_at IS NOT NULL")
    return " AND ".join(where), params


SORTS2 = {**SORTS, "updated": "COALESCE(updated_at, created_at) DESC, id DESC"}


def search(farm_id, state="open", category=None, priority=None, unread=None, sort="priority", limit=50, offset=0) -> list[dict]:
    if sort not in SORTS2:
        raise ValueError(f"Unknown sort: {sort}")
    w, p = _filters(farm_id, state, category, priority, unread)
    return [_clean(r) for r in pool.fetch_all(f"SELECT * FROM alerts WHERE {w} ORDER BY {SORTS2[sort]} LIMIT %s OFFSET %s", (*p, int(limit), int(offset)))]


def count_search(farm_id, state="open", category=None, priority=None, unread=None) -> int:
    w, p = _filters(farm_id, state, category, priority, unread)
    return int(pool.fetch_one(f"SELECT COUNT(*) AS n FROM alerts WHERE {w}", p)["n"])
