"""Shared pieces for the analysis endpoints: profile prefill (never inventing values), field-level errors,
model registration lookup and persistence of a finished analysis."""
from datetime import datetime, timezone

from ..db.repositories import analyses, models
from ..errors import AppError
from ..ml import registry

PROFILE_SOURCE = {"N": "nitrogen", "P": "phosphorus", "K": "potassium", "ph": "soil_ph"}


def field_errors(errors: list[dict], message: str = "Some fields need attention.") -> AppError:
    return AppError(422, "validation_error", message, errors)


def iso_utc(dt) -> str | None:
    """MySQL DATETIMEs are stored as UTC (session time zone is pinned); serialise unambiguously."""
    if dt is None:
        return None
    if isinstance(dt, str):
        return dt
    return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def prefill(body: dict, mapping: dict[str, str], farm: dict | None, labels: dict[str, str]) -> tuple[dict, dict]:
    """Fill ONLY fields the caller left out, from the profile field named in `mapping`.
    Anything still missing stays missing (the caller turns it into a field-level error)."""
    values, sources = dict(body), {}
    for field, profile_key in mapping.items():
        if values.get(field) is not None:
            sources[field] = "request"
            continue
        v = (farm or {}).get(profile_key)
        if v is not None:
            values[field] = v
            sources[field] = f"farm_profile.{profile_key}"
    return values, sources


def require(values: dict, fields: list[str], labels: dict[str, str], use_profile: bool) -> None:
    missing = [f for f in fields if values.get(f) is None]
    if missing:
        hint = " It isn't in your farm profile yet; add it there or type it here." if use_profile else ""
        raise field_errors([{"field": f, "message": f"{labels.get(f, f)} is required.{hint}"} for f in missing])


def model_id_for(task: str) -> int:
    """Id of the active registered model for `task`, registering the trained models first if needed.
    Raises ModelUnavailable (-> 503) if artifacts/reports are missing."""
    row = models.get_active(task)
    if row is None or row["version"] != registry.VERSIONS[task]:
        registry.register_all()
        row = models.get_active(task)
    if row is None:
        raise registry.ModelUnavailable(f"No registered model for {task}.")
    return row["id"]


def persist(user: dict, farm: dict, kind: str, model_id: int | None, input_: dict, output: dict, explanation: dict,
            headline: str, detail: dict) -> dict:
    """Write header + typed detail in one transaction and return {id, created_at, is_demo}."""
    run_id = analyses.create(user["id"], farm["id"], kind, model_id, input_, output, explanation, headline, detail,
                             is_demo=bool(user.get("is_demo")))
    saved = analyses.get(user["id"], run_id)
    _refresh_alerts(user, farm, kind)
    return {"id": run_id, "created_at": iso_utc(saved["created_at"]), "is_demo": bool(saved["is_demo"])}


def _refresh_alerts(user: dict, farm: dict, kind: str) -> None:
    """New crop/fertilizer results can change alerts. The analysis is already saved, so an alert-engine problem must never fail the request."""
    if kind not in ("crop", "fertilizer"):
        return
    try:
        from ..alerts import engine
        engine.evaluate(user, farm)
    except Exception:  # noqa: BLE001
        import logging
        logging.getLogger("agriintel").exception("Alert evaluation after analysis failed")


def cycle_context(user: dict, farm: dict, crop_cycle_id: int | None) -> dict | None:
    """Validate a client-supplied crop cycle: it must belong to this user (and the selected farm). Returns the cycle or None."""
    if crop_cycle_id is None:
        return None
    from ..lifecycle import store
    c = store.cycle_owned(user["id"], crop_cycle_id)
    if not c or c["farm_id"] != farm["id"]:
        raise field_errors([{"field": "crop_cycle_id", "message": "Choose a crop cycle that belongs to the selected farm."}])
    return c


def link_cycle(run_id: int, user_id: int, cycle: dict | None) -> None:
    if cycle:
        from ..db import pool
        pool.execute("UPDATE analysis_runs SET crop_cycle_id = %s WHERE id = %s AND user_id = %s", (cycle["id"], run_id, user_id))
