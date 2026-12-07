"""Dashboard intelligence + Farm Health Indicator endpoints. Never calls the weather provider (uses stored, freshness-labelled data)."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query

from ..deps import current_farm, current_user
from ..errors import AppError
from . import health, insights

router = APIRouter(prefix="/api", tags=["intelligence"])


@router.get("/intelligence")
def overview(user: dict = Depends(current_user), farm: dict = Depends(current_farm)):
    return insights.build(user, farm)


@router.get("/farm-health")
def get_health(farm: dict = Depends(current_farm)):
    """Computed now from current data; not saved."""
    return health.compute(farm)


@router.post("/farm-health/snapshots")
def save_health(farm: dict = Depends(current_farm)):
    res = health.compute(farm)
    out = health.save_snapshot(farm, res)
    if not out["saved"] and out["reason"] == "unavailable":
        raise AppError(409, "health_unavailable", out["message"], {"missing": res["missing"]})
    return {**out, "health": res}


@router.get("/farm-health/history")
def health_history(days: int = Query(90, ge=1, le=730), farm: dict = Depends(current_farm)):
    since = (datetime.now(timezone.utc) - timedelta(days=days)).replace(tzinfo=None)
    return health.history(farm, since)
