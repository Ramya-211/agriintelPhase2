from contextvars import ContextVar

from .. import pool

# The farm the client has selected (X-Farm-Id header, set by middleware). get_by_user only honours it when the farm belongs to that user,
# so every existing farm-scoped endpoint follows the selected farm with no change and an id never grants access to someone else's farm.
selected_farm_id: ContextVar[int | None] = ContextVar("selected_farm_id", default=None)

# Whitelist: column names are never taken from user input.
FIELDS = ("name", "state", "latitude", "longitude", "area_ha", "soil_type", "soil_ph",
          "nitrogen", "phosphorus", "potassium", "irrigation", "current_crop", "season")


def _clean(row: dict | None) -> dict | None:
    if not row:
        return row
    for k in ("latitude", "longitude", "area_ha", "soil_ph", "nitrogen", "phosphorus", "potassium"):
        if row.get(k) is not None:
            row[k] = float(row[k])
    return row


def get_by_user(user_id: int) -> dict | None:
    """The user's selected farm if one was chosen and is theirs, otherwise their oldest farm."""
    sel = selected_farm_id.get()
    if sel is not None:
        row = pool.fetch_one("SELECT * FROM farm_profiles WHERE id = %s AND user_id = %s", (sel, user_id))
        if row:
            return _clean(row)
    return _clean(pool.fetch_one("SELECT * FROM farm_profiles WHERE user_id = %s ORDER BY id LIMIT 1", (user_id,)))


def list_for_user(user_id: int) -> list[dict]:
    return [_clean(r) for r in pool.fetch_all("SELECT * FROM farm_profiles WHERE user_id = %s ORDER BY id", (user_id,))]


def get_owned(user_id: int, farm_id: int) -> dict | None:
    return _clean(pool.fetch_one("SELECT * FROM farm_profiles WHERE id = %s AND user_id = %s", (farm_id, user_id)))


def create(user_id: int, values: dict, completeness_pct: int) -> dict:
    unknown = set(values) - set(FIELDS)
    if unknown:
        raise ValueError(f"Unknown farm fields: {sorted(unknown)}")
    cols = [f for f in FIELDS if f in values]
    rid, _ = pool.execute(f"INSERT INTO farm_profiles ({', '.join(['user_id', *cols, 'completeness_pct'])}) VALUES ({', '.join(['%s'] * (len(cols) + 2))})",
                          (user_id, *[values[c] for c in cols], completeness_pct))
    return get_owned(user_id, rid)


def update_owned(user_id: int, farm_id: int, values: dict, completeness_pct: int) -> dict | None:
    cols = [f for f in FIELDS if f in values]
    sets = ", ".join(f"{c} = %s" for c in [*cols, "completeness_pct"])
    pool.execute(f"UPDATE farm_profiles SET {sets} WHERE id = %s AND user_id = %s", (*[values[c] for c in cols], completeness_pct, farm_id, user_id))
    return get_owned(user_id, farm_id)


def delete_owned(user_id: int, farm_id: int) -> bool:
    return pool.execute("DELETE FROM farm_profiles WHERE id = %s AND user_id = %s", (farm_id, user_id))[1] > 0


def get(farm_id: int) -> dict | None:
    return _clean(pool.fetch_one("SELECT * FROM farm_profiles WHERE id = %s", (farm_id,)))


def upsert(user_id: int, values: dict, completeness_pct: int) -> dict:
    """Create the user's single farm profile, or partially update it. Unknown keys are rejected."""
    unknown = set(values) - set(FIELDS)
    if unknown:
        raise ValueError(f"Unknown farm fields: {sorted(unknown)}")
    cols = [f for f in FIELDS if f in values]
    existing = get_by_user(user_id)
    if existing is None:
        if not values.get("name"):
            raise ValueError("A farm name is required to create the profile.")
        col_list = ", ".join(["user_id", *cols, "completeness_pct"])
        pool.execute(
            f"INSERT INTO farm_profiles ({col_list}) VALUES ({', '.join(['%s'] * (len(cols) + 2))})",
            (user_id, *[values[c] for c in cols], completeness_pct))
    else:
        sets = ", ".join([f"{c} = %s" for c in [*cols, "completeness_pct"]])
        pool.execute(f"UPDATE farm_profiles SET {sets} WHERE id = %s AND user_id = %s", (*[values[c] for c in cols], completeness_pct, existing["id"], user_id))
    return get_by_user(user_id)
