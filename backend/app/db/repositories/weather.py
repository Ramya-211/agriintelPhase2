from .. import pool


def _clean(r):
    if r:
        r["payload_json"] = pool.jload(r["payload_json"]); r["risks_json"] = pool.jload(r["risks_json"])
        for k in ("temp_c", "humidity_pct", "rain_mm", "wind_kmh"):
            if r.get(k) is not None:
                r[k] = float(r[k])
    return r


def add(farm_id, provider, temp_c, humidity_pct, rain_mm, wind_kmh, payload, risks=None, fetched_at=None) -> int:
    cols, vals = "farm_id, provider, temp_c, humidity_pct, rain_mm, wind_kmh, payload_json, risks_json", [farm_id, provider, temp_c, humidity_pct, rain_mm, wind_kmh, pool.jdump(payload), pool.jdump(risks)]
    if fetched_at is not None:
        cols += ", fetched_at"; vals.append(fetched_at)
    new_id, _ = pool.execute(f"INSERT INTO weather_records ({cols}) VALUES ({', '.join(['%s'] * len(vals))})", vals)
    return new_id


def latest(farm_id):
    return _clean(pool.fetch_one("SELECT * FROM weather_records WHERE farm_id = %s ORDER BY fetched_at DESC, id DESC LIMIT 1", (farm_id,)))


def series(farm_id, since=None):
    params, extra = [farm_id], ""
    if since:
        extra = "AND fetched_at >= %s"; params.append(since)
    return [_clean(r) for r in pool.fetch_all(f"SELECT * FROM weather_records WHERE farm_id = %s {extra} ORDER BY fetched_at", params)]


def get(farm_id, weather_id):
    """Farm-scoped lookup: another farm's snapshot id is indistinguishable from a missing one."""
    return _clean(pool.fetch_one("SELECT * FROM weather_records WHERE id = %s AND farm_id = %s", (weather_id, farm_id)))


def recent(farm_id, limit=20):
    return [_clean(r) for r in pool.fetch_all("SELECT * FROM weather_records WHERE farm_id = %s ORDER BY fetched_at DESC, id DESC LIMIT %s", (farm_id, int(limit)))]
