"""Alert endpoints. The farm always comes from the signed-in user (current_farm); an alert id from another farm is a 404."""
from fastapi import APIRouter, Depends, Query

from ..db.repositories import alerts
from ..deps import current_farm, current_user
from ..errors import AppError
from ..weather.service import iso
from . import engine

router = APIRouter(prefix="/api/alerts", tags=["alerts"])
SEV = "^(critical|high|medium|low|info)$"


def _item(a: dict, detail: bool = False) -> dict:
    ev = a.get("evidence_json") or {}
    out = {"id": a["id"], "category": a["category"], "severity": a["priority"], "title": a["title"], "what_happened": a["what_text"],
           "why_it_matters": a["why_text"], "what_you_could_consider": a["action_text"], "advisory": True, "dedupe_key": a["dedupe_key"], "rule_id": a.get("rule_id"),
           "is_read": a["read_at"] is not None, "is_resolved": a["resolved_at"] is not None, "resolved_reason": a.get("resolved_reason"), "is_demo": bool(a["is_demo"]),
           "created_at": iso(a["created_at"]), "updated_at": iso(a.get("updated_at")), "read_at": iso(a["read_at"]), "resolved_at": iso(a["resolved_at"]),
           "evidence": ev.get("evidence"), "threshold": ev.get("threshold"), "source": ev.get("source"),
           "source_refs": {"analysis_run_id": a["source_run_id"], "weather_snapshot_id": a["source_weather_id"]}}
    return out


def _get(farm, alert_id):
    a = alerts.get_full(farm["id"], alert_id)
    if not a:
        raise AppError(404, "not_found", "That alert wasn't found.")
    return a


@router.get("")
def list_alerts(state: str = Query("open", pattern="^(open|resolved|all)$"), category: str | None = Query(None, pattern="^(weather|crop|yield|fertilizer|farm)$"),
                severity: str | None = Query(None, pattern=SEV), unread: bool | None = None,
                sort: str = Query("severity", pattern="^(severity|newest|oldest|updated)$"), limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
                farm: dict = Depends(current_farm)):
    sort_key = "priority" if sort == "severity" else sort
    rows = alerts.search(farm["id"], state, category, severity, unread, sort_key, limit, offset)
    return {"items": [_item(r) for r in rows], "total": alerts.count_search(farm["id"], state, category, severity, unread),
            "counts": alerts.counts(farm["id"]), "limit": limit, "offset": offset, "state": state, "sort": sort}


@router.post("/evaluate")
def evaluate(user: dict = Depends(current_user), farm: dict = Depends(current_farm)):
    """Run the rules now against stored data. Never calls the weather provider."""
    return engine.evaluate(user, farm)


@router.get("/{alert_id}")
def get_alert(alert_id: int, farm: dict = Depends(current_farm)):
    a = _get(farm, alert_id)
    return {**_item(a, True), "history": [{"event": e["event"], "detail": e["detail_json"], "at": iso(e["created_at"])} for e in alerts.events(farm["id"], alert_id)]}


@router.post("/{alert_id}/read")
def mark_read(alert_id: int, farm: dict = Depends(current_farm)):
    _get(farm, alert_id)
    return _item(alerts.read_alert(farm["id"], alert_id))


@router.post("/{alert_id}/resolve")
def resolve(alert_id: int, farm: dict = Depends(current_farm)):
    _get(farm, alert_id)
    return _item(alerts.resolve_alert(farm["id"], alert_id))
