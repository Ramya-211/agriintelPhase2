from .. import pool


def add(farm_id, score, components, formula_version, created_at=None) -> int:
    cols, vals = "farm_id, score, components_json, formula_version", [farm_id, score, pool.jdump(components), formula_version]
    if created_at is not None:
        cols += ", created_at"; vals.append(created_at)
    new_id, _ = pool.execute(f"INSERT INTO farm_health_snapshots ({cols}) VALUES ({', '.join(['%s'] * len(vals))})", vals)
    return new_id


def series(farm_id, since=None):
    params, extra = [farm_id], ""
    if since:
        extra = "AND created_at >= %s"; params.append(since)
    rows = pool.fetch_all(f"SELECT * FROM farm_health_snapshots WHERE farm_id = %s {extra} ORDER BY created_at", params)
    for r in rows:
        r["score"] = float(r["score"]); r["components_json"] = pool.jload(r["components_json"])
    return rows


def latest(farm_id):
    rows = series(farm_id)
    return rows[-1] if rows else None
