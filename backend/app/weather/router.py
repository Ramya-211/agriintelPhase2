"""Weather endpoints (authenticated, farm-scoped; coordinates always come from the user's own profile)."""
from fastapi import APIRouter, Depends, Query

from ..deps import current_farm, current_user
from . import risks, service

router = APIRouter(prefix="/api/weather", tags=["weather"])


def _after_fetch(user, farm, result):
    """Fresh data may change alerts: evaluate rules only when a NEW snapshot was just stored."""
    if result["freshness"]["state"] == "live":
        from ..alerts import engine
        result["alerts"] = {k: v for k, v in engine.evaluate(user, farm).items() if k in ("counts", "skipped")}
    return result


@router.get("")
def get_weather(user: dict = Depends(current_user), farm: dict = Depends(current_farm)):
    """Current conditions + 7-day forecast. Refreshes from the provider when the stored snapshot is older than the freshness window;
    if the provider fails, the previous snapshot is returned labelled `cached` with its age (or 503 when there is none)."""
    return _after_fetch(user, farm, service.get_weather(farm))


@router.post("/refresh")
def refresh(user: dict = Depends(current_user), farm: dict = Depends(current_farm)):
    """Force a provider call (rate-limited to once a minute)."""
    return _after_fetch(user, farm, service.get_weather(farm, force=True))


@router.get("/history")
def snapshots(limit: int = Query(20, ge=1, le=100), farm: dict = Depends(current_farm)):
    return {"items": service.history(farm, limit)}


@router.get("/thresholds")
def thresholds():
    return {"thresholds": risks.THRESHOLDS, "notes": risks.__doc__}
