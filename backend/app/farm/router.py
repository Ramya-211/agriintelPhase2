from fastapi import APIRouter, Depends

from ..db.repositories import farms
from ..deps import current_user
from ..errors import AppError
from . import completeness, options
from .schemas import FarmIn

router = APIRouter(prefix="/api/farm", tags=["farm"])


def _payload(profile: dict | None) -> dict:
    return {"profile": profile, "completeness": completeness.compute(profile or {})}


@router.get("/options")
def get_options():
    """Allowed values for the profile form (states/seasons/crops mirror the model datasets)."""
    return options.all_options()


@router.get("")
def get_profile(user: dict = Depends(current_user)):
    return _payload(farms.get_by_user(user["id"]))


@router.put("")
def save_profile(body: FarmIn, user: dict = Depends(current_user)):
    """Create or partially update the profile. Only fields present in the request body change."""
    values = body.model_dump(exclude_unset=True)
    existing = farms.get_by_user(user["id"])
    if existing is None and not values.get("name"):
        raise AppError(422, "validation_error", "Give your farm a name to get started.", [{"field": "name", "message": "Give your farm a name to get started."}])
    if existing is not None and "name" in values and not values["name"]:
        raise AppError(422, "validation_error", "Your farm needs a name.", [{"field": "name", "message": "Your farm needs a name."}])
    merged = {**(existing or {}), **values}
    pct = completeness.compute(merged)["pct"]
    return _payload(farms.upsert(user["id"], values, pct))
