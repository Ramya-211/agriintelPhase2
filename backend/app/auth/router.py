from fastapi import APIRouter, Depends, Request, Response

from ..config import get_settings
from ..db.repositories import farms, users
from ..deps import current_user
from ..errors import AppError
from . import security
from .schemas import LoginIn, PasswordChangeIn, RegisterIn, UserOut
from .throttle import login_throttle

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_cookie(resp: Response, user: dict) -> None:
    s = get_settings()
    resp.set_cookie(security.COOKIE_NAME, security.create_token(user["id"], user["token_version"]),
                    max_age=s.jwt_expire_minutes * 60, httponly=True, samesite="lax", secure=s.cookie_secure, path="/")


def _out(user: dict) -> UserOut:
    return UserOut(id=user["id"], email=user["email"], name=user["name"], is_demo=bool(user["is_demo"]),
                   has_farm_profile=farms.get_by_user(user["id"]) is not None)


@router.post("/register", response_model=UserOut, status_code=201)
def register(body: RegisterIn, response: Response):
    try:
        uid = users.create(body.email, body.name, security.hash_password(body.password))
    except users.DuplicateEmail:
        raise AppError(409, "email_taken", "An account with this email already exists.", [{"field": "email", "message": "An account with this email already exists."}])
    user = users.get_by_id(uid)
    _set_cookie(response, user)
    return _out(user)


@router.post("/login", response_model=UserOut)
def login(body: LoginIn, request: Request, response: Response):
    key = f"{request.client.host if request.client else 'unknown'}|{body.email.lower()}"
    wait = login_throttle.retry_after(key)
    if wait:
        raise AppError(429, "too_many_attempts", f"Too many failed attempts. Try again in {max(1, wait // 60)} minute(s).", {"retry_after_s": wait})
    user = users.get_by_email(body.email)
    ok = security.verify_password(body.password, user["password_hash"] if user else None)
    if not user or not ok:
        login_throttle.record_failure(key)
        raise AppError(401, "invalid_credentials", "Incorrect email or password.")
    login_throttle.reset(key)
    if security.needs_rehash(user["password_hash"]):
        users.update_password(user["id"], security.hash_password(body.password))
    _set_cookie(response, user)
    return _out(user)


@router.post("/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(security.COOKIE_NAME, path="/")


@router.get("/me", response_model=UserOut)
def me(user: dict = Depends(current_user)):
    return _out(user)


@router.post("/password", status_code=204)
def change_password(body: PasswordChangeIn, response: Response, user: dict = Depends(current_user)):
    if not security.verify_password(body.current_password, user["password_hash"]):
        raise AppError(400, "wrong_password", "Your current password is incorrect.", [{"field": "current_password", "message": "Your current password is incorrect."}])
    users.update_password(user["id"], security.hash_password(body.new_password))
    users.bump_token_version(user["id"])  # signs out every other session
    _set_cookie(response, users.get_by_id(user["id"]))
