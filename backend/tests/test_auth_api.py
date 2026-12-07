import time
import jwt
import pytest
from mysql.connector import errors as mysql_errors
from app.auth import security
from app.auth.throttle import LoginThrottle
from app.config import get_settings
from app.db import pool
from app.db.repositories import users
from tests.helpers import PW, register


def _secret():
    return get_settings().jwt_secret


# ---------- registration ----------
def test_register_creates_account_and_logs_in(client):
    r = register(client)
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "farmer@example.com" and body["has_farm_profile"] is False and "password" not in str(body).lower()
    assert client.get("/api/auth/me").json()["name"] == "Asha Rao"


def test_session_cookie_flags(client):
    set_cookie = register(client).headers["set-cookie"].lower()
    assert "httponly" in set_cookie and "samesite=lax" in set_cookie and "path=/" in set_cookie


def test_password_is_stored_as_argon2id_never_plaintext(client):
    register(client)
    h = users.get_by_email("farmer@example.com")["password_hash"]
    assert h.startswith("$argon2id$") and PW not in h


@pytest.mark.parametrize("payload,field,fragment", [
    ({"email": "farmer@example.com", "name": "A", "password": "short1"}, "password", "at least 10"),
    ({"email": "farmer@example.com", "name": "A", "password": "onlyletterslong"}, "password", "one number"),
    ({"email": "farmer@example.com", "name": "A", "password": "1234567890123"}, "password", "one letter"),
    ({"email": "not-an-email", "name": "A", "password": PW}, "email", ""),
    ({"email": "farmer@example.com", "name": "   ", "password": PW}, "name", "Enter your name"),
])
def test_register_validation_returns_field_level_messages(client, payload, field, fragment):
    r = client.post("/api/auth/register", json=payload)
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "validation_error"
    hit = [d for d in err["details"] if d["field"] == field]
    assert hit and fragment in hit[0]["message"] and not hit[0]["message"].startswith("Value error")


def test_duplicate_email_is_case_insensitive_and_field_mapped(client, make_client):
    register(client)
    r = register(make_client(), email="FARMER@Example.com")
    assert r.status_code == 409 and r.json()["error"]["code"] == "email_taken"
    assert r.json()["error"]["details"][0]["field"] == "email"


# ---------- login ----------
def test_login_success(client, make_client):
    register(client)
    c2 = make_client()
    r = c2.post("/api/auth/login", json={"email": "Farmer@example.com", "password": PW})
    assert r.status_code == 200 and c2.get("/api/auth/me").status_code == 200


def test_wrong_password_and_unknown_email_look_identical(client):
    register(client)
    a = client.post("/api/auth/login", json={"email": "farmer@example.com", "password": "WrongPass123"})
    b = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "WrongPass123"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json() and a.json()["error"]["code"] == "invalid_credentials"  # no account enumeration


def test_login_throttle_blocks_after_repeated_failures_even_for_correct_password(client):
    register(client)
    for _ in range(5):
        assert client.post("/api/auth/login", json={"email": "farmer@example.com", "password": "WrongPass123"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "farmer@example.com", "password": PW})
    assert r.status_code == 429 and r.json()["error"]["code"] == "too_many_attempts"
    # a different account from the same client is not locked out
    assert client.post("/api/auth/login", json={"email": "other@example.com", "password": "x"}).status_code == 401


def test_throttle_window_expires_and_success_resets():
    t = [0.0]
    th = LoginThrottle(max_failures=2, window_s=60, clock=lambda: t[0])
    th.record_failure("k"); th.record_failure("k")
    assert th.retry_after("k") > 0
    t[0] = 61
    assert th.retry_after("k") == 0
    th.record_failure("k"); th.reset("k")
    assert th.retry_after("k") == 0


# ---------- sessions / tokens ----------
def test_me_requires_authentication(client):
    r = client.get("/api/auth/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "not_authenticated"


def test_logout_clears_session(client):
    register(client)
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def _forge(client, **claims):
    base = {"sub": "1", "tv": 0, "iat": int(time.time()), "exp": int(time.time()) + 600}
    return client.cookies.set(security.COOKIE_NAME, jwt.encode({**base, **claims}, _secret(), algorithm="HS256"))


def test_tampered_token_rejected(client):
    register(client)
    good = client.cookies.get(security.COOKIE_NAME)
    client.cookies.set(security.COOKIE_NAME, good[:-3] + ("AAA" if not good.endswith("AAA") else "BBB"))
    assert client.get("/api/auth/me").status_code == 401


def test_token_signed_with_wrong_secret_rejected(client):
    uid = users.create("a@example.com", "A", "h")
    client.cookies.set(security.COOKIE_NAME, jwt.encode({"sub": str(uid), "tv": 0, "exp": int(time.time()) + 600}, "x" * 48, algorithm="HS256"))
    assert client.get("/api/auth/me").status_code == 401


def test_alg_none_token_rejected(client):
    uid = users.create("a@example.com", "A", "h")
    client.cookies.set(security.COOKIE_NAME, jwt.encode({"sub": str(uid), "tv": 0, "exp": int(time.time()) + 600}, None, algorithm="none"))
    assert client.get("/api/auth/me").status_code == 401


def test_expired_token_rejected(client):
    uid = users.create("a@example.com", "A", "h")
    _forge(client, sub=str(uid), exp=int(time.time()) - 5)
    assert client.get("/api/auth/me").status_code == 401


def test_token_for_deleted_user_rejected(client):
    register(client)
    users.delete(users.get_by_email("farmer@example.com")["id"])
    assert client.get("/api/auth/me").status_code == 401


# ---------- password change ----------
def test_password_change_flow_and_other_sessions_signed_out(client, make_client):
    register(client)
    other_session = make_client()
    other_session.post("/api/auth/login", json={"email": "farmer@example.com", "password": PW})
    assert other_session.get("/api/auth/me").status_code == 200

    bad = client.post("/api/auth/password", json={"current_password": "nope12345678", "new_password": "Harvest2027y"})
    assert bad.status_code == 400 and bad.json()["error"]["details"][0]["field"] == "current_password"

    assert client.post("/api/auth/password", json={"current_password": PW, "new_password": "Harvest2027y"}).status_code == 204
    assert client.get("/api/auth/me").status_code == 200            # this session keeps working (fresh cookie)
    assert other_session.get("/api/auth/me").status_code == 401     # every other session is invalidated
    assert make_client().post("/api/auth/login", json={"email": "farmer@example.com", "password": PW}).status_code == 401
    assert make_client().post("/api/auth/login", json={"email": "farmer@example.com", "password": "Harvest2027y"}).status_code == 200


def test_new_password_must_meet_policy(client):
    register(client)
    r = client.post("/api/auth/password", json={"current_password": PW, "new_password": "short"})
    assert r.status_code == 422


# ---------- CSRF / config / outages ----------
def test_cross_site_write_is_rejected_but_allowed_origin_works(make_client):
    evil = make_client(headers={"origin": "http://evil.example"})
    assert register(evil).status_code == 403 and register(evil).json()["error"]["code"] == "origin_not_allowed"
    good = make_client(headers={"origin": get_settings().cors_origin_list[0]})
    assert register(good, email="ok@example.com").status_code == 201


def test_startup_fails_fast_without_a_strong_secret(monkeypatch):
    monkeypatch.setattr(security, "get_settings", lambda: type("S", (), {"jwt_secret": "short"})())
    with pytest.raises(security.ConfigError):
        security.assert_configured()


def test_database_outage_returns_structured_503_not_a_blank_error(client, monkeypatch):
    register(client)

    def boom(*a, **k):
        raise mysql_errors.InterfaceError("connection refused")
    monkeypatch.setattr(pool, "_make_pool", boom)
    monkeypatch.setattr(pool, "_pool", None)
    r = client.get("/api/auth/me")
    assert r.status_code == 503 and r.json()["error"]["code"] == "database_unavailable"


def test_server_refuses_to_start_on_a_stale_schema(monkeypatch):
    from fastapi.testclient import TestClient
    from app.db import migrate
    from app.main import app
    monkeypatch.setattr(migrate, "pending", lambda: ["002_token_version.sql"])
    with pytest.raises(RuntimeError, match="out of date"):
        with TestClient(app):
            pass
