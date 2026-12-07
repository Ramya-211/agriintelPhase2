from fastapi import Request

from .auth import security
from .db.repositories import farms, users
from .errors import AppError


def _unauth():
    return AppError(401, "not_authenticated", "Please log in to continue.")


def current_user(request: Request) -> dict:
    token = request.cookies.get(security.COOKIE_NAME)
    claims = security.decode_token(token) if token else None
    if not claims:
        raise _unauth()
    user = users.get_by_id(int(claims["sub"]))
    # token_version mismatch = password changed since this token was issued.
    if not user or user["token_version"] != claims["tv"]:
        raise _unauth()
    return user


def current_farm(request: Request) -> dict:
    """The signed-in user's farm. Every farm-scoped route uses this, so ids are never taken from the client."""
    user = current_user(request)
    farm = farms.get_by_user(user["id"])
    if not farm:
        raise AppError(409, "farm_profile_required", "Create your farm profile first.", {"next": "/app/profile"})
    return farm
