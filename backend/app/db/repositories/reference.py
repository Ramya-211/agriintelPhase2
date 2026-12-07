from .. import pool


def replace_all(rows: list[tuple]) -> int:
    """rows: (crop, crop_year, season, state, area_ha, production, yield_t_ha, annual_rainfall)"""
    with pool.connection() as conn:
        pool.execute("DELETE FROM reference_crop_yield", conn=conn)
        cur = conn.cursor()
        try:
            cur.executemany(
                "INSERT INTO reference_crop_yield (crop, crop_year, season, state, area_ha, production, yield_t_ha, annual_rainfall) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)", rows)
        finally:
            cur.close()
    return len(rows)


def series(crop, state, season=None):
    params, extra = [crop, state], ""
    if season:
        extra = "AND season = %s"; params.append(season)
    return pool.fetch_all(
        f"SELECT crop_year, season, AVG(yield_t_ha) AS yield_t_ha, COUNT(*) AS n FROM reference_crop_yield WHERE crop = %s AND state = %s {extra} GROUP BY crop_year, season ORDER BY crop_year", params)


def supported_crops():
    return pool.fetch_all("SELECT crop, COUNT(*) AS n, MIN(crop_year) AS first_year, MAX(crop_year) AS last_year FROM reference_crop_yield GROUP BY crop ORDER BY crop")
