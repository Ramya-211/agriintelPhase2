"""Password hashing (Argon2id) and session tokens (signed JWT carried in an httpOnly cookie)."""
import time
import uuid

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from ..config import get_settings

COOKIE_NAME = "agriintel_session"
_hasher = PasswordHasher()  # argon2id with the library's current recommended parameters
# Verified against when the email is unknown, so "no such user" costs the same time as "wrong password".
_DUMMY_HASH = _hasher.hash("agriintel-timing-equaliser")


class ConfigError(RuntimeError):
    pass


def assert_configured() -> None:
    if len(get_settings().jwt_secret) < 32:
        raise ConfigError("JWT_SECRET is missing or too short (need 32+ chars). Generate one: python -c \"import secrets; print(secrets.token_urlsafe(48))\"")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def create_token(user_id: int, token_version: int) -> str:
    s = get_settings()
    now = int(time.time())
    return jwt.encode({"sub": str(user_id), "tv": token_version, "iat": now, "exp": now + s.jwt_expire_minutes * 60, "jti": uuid.uuid4().hex},
                      s.jwt_secret, algorithm="HS256")


def decode_token(token: str) -> dict | None:
    """Returns claims, or None for anything invalid/expired/tampered. Algorithm is pinned (no 'none' attacks)."""
    try:
        return jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"], options={"require": ["exp", "sub", "tv"]})
    except jwt.PyJWTError:
        return None
