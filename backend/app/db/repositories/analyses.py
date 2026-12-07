"""analysis_runs header + typed detail row, always written in one transaction."""
from .. import pool

DETAIL_SQL = {
    "crop": ("INSERT INTO crop_analyses (run_id, top_crop, top_confidence) VALUES (%s,%s,%s)", ("top_crop", "top_confidence")),
    "yield": ("INSERT INTO yield_predictions (run_id, crop, state, season, predicted_t_ha, interval_low, interval_high) VALUES (%s,%s,%s,%s,%s,%s,%s)",
              ("crop", "state", "season", "predicted_t_ha", "interval_low", "interval_high")),
    "fertilizer": ("INSERT INTO fertilizer_analyses (run_id, target_crop, n_status, p_status, k_status, product, product_source) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                   ("target_crop", "n_status", "p_status", "k_status", "product", "product_source")),
}
DETAIL_TABLE = {"crop": "crop_analyses", "yield": "yield_predictions", "fertilizer": "fertilizer_analyses"}


def create(user_id, farm_id, kind, model_id, input_, output, explanation, headline, detail: dict, is_demo=False, created_at=None) -> int:
    if kind not in DETAIL_SQL:
        raise ValueError(f"Unknown analysis kind: {kind}")
    sql, keys = DETAIL_SQL[kind]
    with pool.connection() as conn:
        cols = "user_id, farm_id, kind, model_id, input_json, output_json, explanation_json, headline, is_demo"
        vals = [user_id, farm_id, kind, model_id, pool.jdump(input_), pool.jdump(output), pool.jdump(explanation), headline, int(is_demo)]
        ph = ", ".join(["%s"] * len(vals))
        if created_at is not None:
            cols += ", created_at"; vals.append(created_at); ph += ", %s"
        run_id, _ = pool.execute(f"INSERT INTO analysis_runs ({cols}) VALUES ({ph})", vals, conn=conn)
        pool.execute(sql, (run_id, *[detail[k] for k in keys]), conn=conn)
    return run_id


def _clean(r):
    if r:
        for k in ("input_json", "output_json", "explanation_json"):
            r[k] = pool.jload(r.get(k))
    return r


def get(user_id: int, run_id: int) -> dict | None:
    """Ownership enforced in SQL: another user's run is indistinguishable from a missing one."""
    run = pool.fetch_one("SELECT * FROM analysis_runs WHERE id = %s AND user_id = %s", (run_id, user_id))
    if not run:
        return None
    detail = pool.fetch_one(f"SELECT * FROM {DETAIL_TABLE[run['kind']]} WHERE run_id = %s", (run_id,))
    run["detail"] = detail
    run["model"] = pool.fetch_one("SELECT id, task, algorithm, version, trained_at, metrics_json FROM model_metadata WHERE id = %s", (run["model_id"],)) if run["model_id"] else None
    if run["model"]:
        run["model"]["metrics_json"] = pool.jload(run["model"]["metrics_json"])
    return _clean(run)


def list_for_user(user_id: int, kind=None, since=None, limit=50, offset=0) -> list[dict]:
    where, params = ["user_id = %s"], [user_id]
    if kind:
        where.append("kind = %s"); params.append(kind)
    if since:
        where.append("created_at >= %s"); params.append(since)
    return pool.fetch_all(
        "SELECT id, kind, headline, model_id, is_demo, created_at FROM intelligence_history "
        f"WHERE {' AND '.join(where)} ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
        (*params, int(limit), int(offset)))


def count_for_user(user_id: int, kind=None, since=None) -> int:
    where, params = ["user_id = %s"], [user_id]
    if kind:
        where.append("kind = %s"); params.append(kind)
    if since:
        where.append("created_at >= %s"); params.append(since)
    return int(pool.fetch_one(f"SELECT COUNT(*) AS n FROM analysis_runs WHERE {' AND '.join(where)}", params)["n"])


def latest(user_id: int, kind: str) -> dict | None:
    row = pool.fetch_one("SELECT id FROM analysis_runs WHERE user_id = %s AND kind = %s ORDER BY created_at DESC, id DESC LIMIT 1", (user_id, kind))
    return get(user_id, row["id"]) if row else None


def yield_series(user_id: int, since=None) -> list[dict]:
    """Saved yield predictions for the analytics trend chart."""
    params, extra = [user_id], ""
    if since:
        extra = "AND r.created_at >= %s"; params.append(since)
    rows = pool.fetch_all(
        "SELECT r.created_at, y.crop, y.state, y.predicted_t_ha, y.interval_low, y.interval_high, r.is_demo "
        f"FROM analysis_runs r JOIN yield_predictions y ON y.run_id = r.id WHERE r.user_id = %s {extra} ORDER BY r.created_at", params)
    for r in rows:
        for k in ("predicted_t_ha", "interval_low", "interval_high"):
            r[k] = None if r[k] is None else float(r[k])
    return rows


def crop_counts(user_id: int, since=None) -> list[dict]:
    params, extra = [user_id], ""
    if since:
        extra = "AND r.created_at >= %s"; params.append(since)
    return pool.fetch_all(
        f"SELECT c.top_crop AS crop, COUNT(*) AS n FROM analysis_runs r JOIN crop_analyses c ON c.run_id = r.id WHERE r.user_id = %s {extra} "
        "GROUP BY c.top_crop ORDER BY n DESC, crop", params)
