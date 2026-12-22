"""Tests de l'authentification Pitchside (sans réseau, sans vraie API de scores)."""

from __future__ import annotations

import base64
import json
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TEST_JWT_SECRET = "pitchside-test-secret-0123456789abcdefghijklmnopqrstuvwxyz"
OTHER_JWT_SECRET = "another-pitchside-secret-zyxwvutsrqponmlkjihgfedcba9876543210"
VALID_PASSWORD = "CorrectHorse!123"
PROD_ORIGIN = "https://hamadaltaa.github.io"

# Configuration obligatoire AVANT l'import de main : main lit APP_ENV et
# CORS_ORIGINS au chargement du module. Le moteur SQLAlchemy étant créé
# paresseusement au lifespan, la fixture remplace DATABASE_URL par une base
# SQLite dans tmp_path avant chaque TestClient. On ne pointe jamais vers dev.db.
os.environ["APP_ENV"] = "test"
os.environ["JWT_SECRET"] = TEST_JWT_SECRET
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["CORS_ORIGINS"] = (
    f"{PROD_ORIGIN},http://localhost:5500,http://127.0.0.1:5500"
)

import jwt  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import auth  # noqa: E402
import db  # noqa: E402
import main  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    database_path = tmp_path / "pitchside_auth_test.db"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_path.as_posix()}")
    # Si main a déjà été importé par un autre module de test avant celui-ci,
    # sa constante APP_ENV ne reflète pas forcément l'environnement de test.
    monkeypatch.setattr(main, "APP_ENV", "test")

    db.dispose_engine()
    with auth._rate_limit_lock:
        auth._login_failures.clear()

    try:
        with TestClient(main.app) as test_client:
            yield test_client
    finally:
        db.dispose_engine()
        with auth._rate_limit_lock:
            auth._login_failures.clear()


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _register_ok(
    client: TestClient,
    email: str = "alice@example.com",
    password: str = VALID_PASSWORD,
    display_name: str = "Alice",
) -> dict:
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "display_name": display_name},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _encode_token(
    user_id: int,
    *,
    secret: str = TEST_JWT_SECRET,
    exp_offset: int = 3600,
) -> str:
    now = int(time.time())
    payload = {"sub": str(user_id), "iat": now, "exp": now + exp_offset}
    return jwt.encode(payload, secret, algorithm="HS256")


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _alg_none_token(user_id: int) -> str:
    now = int(time.time())
    header = _b64url(
        json.dumps({"alg": "none", "typ": "JWT"}, separators=(",", ":")).encode("utf-8")
    )
    payload = _b64url(
        json.dumps(
            {"sub": str(user_id), "iat": now, "exp": now + 3600},
            separators=(",", ":"),
        ).encode("utf-8")
    )
    return f"{header}.{payload}."


# ---------------------------------------------------------------------------
# Inscription
# ---------------------------------------------------------------------------


def test_register_success_normalizes_email_and_returns_expected_shape(client):
    response = client.post(
        "/api/auth/register",
        json={
            "email": "  New.User@Example.COM  ",
            "password": VALID_PASSWORD,
            "display_name": "  Alice  ",
        },
    )

    assert response.status_code == 201, response.text
    data = response.json()
    assert set(data) == {"access_token", "token_type", "user"}
    assert isinstance(data["access_token"], str) and data["access_token"]
    assert data["token_type"] == "bearer"
    assert set(data["user"]) == {"id", "email", "display_name"}
    assert isinstance(data["user"]["id"], int) and data["user"]["id"] > 0
    assert data["user"]["email"] == "new.user@example.com"
    assert data["user"]["display_name"] == "Alice"


@pytest.mark.parametrize(
    "extra_payload",
    [
        pytest.param({}, id="absent"),
        pytest.param({"display_name": None}, id="null"),
        pytest.param({"display_name": ""}, id="empty"),
        pytest.param({"display_name": "   "}, id="whitespace"),
    ],
)
def test_register_empty_or_missing_display_name_is_null(client, extra_payload):
    payload = {
        "email": "null.display@example.com",
        "password": VALID_PASSWORD,
        **extra_payload,
    }

    response = client.post("/api/auth/register", json=payload)

    assert response.status_code == 201, response.text
    assert response.json()["user"]["display_name"] is None


def test_register_duplicate_email_different_case_returns_409(client):
    first = client.post(
        "/api/auth/register",
        json={
            "email": "Case.User@Example.com",
            "password": VALID_PASSWORD,
            "display_name": "First",
        },
    )
    assert first.status_code == 201, first.text

    second = client.post(
        "/api/auth/register",
        json={
            "email": "  CASE.USER@EXAMPLE.COM  ",
            "password": VALID_PASSWORD,
            "display_name": "Second",
        },
    )

    assert second.status_code == 409, second.text
    body = second.json()
    assert set(body) == {"detail"}
    detail = body["detail"]
    assert isinstance(detail, dict)
    assert set(detail) == {"code", "message"}
    assert detail["code"] == "EMAIL_TAKEN"
    assert isinstance(detail["message"], str) and detail["message"]


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(
            {"email": "valid@example.com", "password": "1234567"},
            id="password-7-chars",
        ),
        pytest.param(
            {"email": "valid@example.com", "password": "a" * 129},
            id="password-129-chars",
        ),
        pytest.param(
            {"email": "not-an-email", "password": VALID_PASSWORD},
            id="invalid-email",
        ),
        pytest.param(
            {
                "email": "valid@example.com",
                "password": VALID_PASSWORD,
                "display_name": "a",
            },
            id="display-name-1-char",
        ),
    ],
)
def test_register_validation_returns_422_validation_format(client, payload):
    response = client.post("/api/auth/register", json=payload)

    assert response.status_code == 422, response.text
    body = response.json()
    assert set(body) == {"detail"}
    detail = body["detail"]
    assert isinstance(detail, dict)
    assert set(detail) == {"code", "message"}
    assert detail["code"] == "VALIDATION"
    assert isinstance(detail["message"], str) and detail["message"]


# ---------------------------------------------------------------------------
# Connexion
# ---------------------------------------------------------------------------


def test_login_success_has_same_format_as_register(client):
    registered = _register_ok(client, email="login.ok@example.com", display_name="Bob")

    response = client.post(
        "/api/auth/login",
        json={"email": "LOGIN.OK@example.com", "password": VALID_PASSWORD},
    )

    assert response.status_code == 200, response.text
    data = response.json()
    assert set(data) == {"access_token", "token_type", "user"}
    assert isinstance(data["access_token"], str) and data["access_token"]
    assert data["token_type"] == "bearer"
    assert set(data["user"]) == {"id", "email", "display_name"}
    assert data["user"] == registered["user"]


def test_login_invalid_credentials_same_body_for_wrong_password_and_unknown_email(client):
    _register_ok(client, email="known@example.com")

    wrong_password = client.post(
        "/api/auth/login",
        json={"email": "known@example.com", "password": "WrongPassword!1"},
    )
    unknown_email = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": VALID_PASSWORD},
    )

    assert wrong_password.status_code == 401, wrong_password.text
    assert unknown_email.status_code == 401, unknown_email.text
    assert wrong_password.content == unknown_email.content
    detail = wrong_password.json()["detail"]
    assert set(detail) == {"code", "message"}
    assert detail["code"] == "INVALID_CREDENTIALS"
    assert isinstance(detail["message"], str) and detail["message"]


def test_login_ignores_display_name_and_short_password_is_401_not_422(client):
    _register_ok(client, email="ignore@example.com")

    with_extra_field = client.post(
        "/api/auth/login",
        json={
            "email": "ignore@example.com",
            "password": VALID_PASSWORD,
            "display_name": "Champ ignoré",
        },
    )
    assert with_extra_field.status_code == 200, with_extra_field.text

    short_password = client.post(
        "/api/auth/login",
        json={"email": "ignore@example.com", "password": "1234567"},
    )
    assert short_password.status_code == 401, short_password.text
    assert short_password.json()["detail"]["code"] == "INVALID_CREDENTIALS"


# ---------------------------------------------------------------------------
# /me
# ---------------------------------------------------------------------------


def test_me_returns_user_for_valid_token(client):
    registered = _register_ok(client, email="me@example.com", display_name="Me User")

    response = client.get(
        "/api/auth/me", headers=_bearer(registered["access_token"])
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"user"}
    assert set(body["user"]) == {"id", "email", "display_name"}
    assert body["user"] == registered["user"]


@pytest.mark.parametrize(
    "case",
    ["missing", "tampered", "expired", "wrong-key", "alg-none"],
)
def test_me_rejects_invalid_tokens(client, case):
    registered = _register_ok(client, email="tokens@example.com")
    user_id = registered["user"]["id"]
    valid_token = registered["access_token"]

    if case == "missing":
        headers: dict[str, str] = {}
    elif case == "tampered":
        header_part, payload_part, signature = valid_token.split(".")
        # Modifier le premier caractère de la signature change forcément les octets.
        replacement = "A" if signature[0] != "A" else "B"
        headers = _bearer(
            ".".join([header_part, payload_part, replacement + signature[1:]])
        )
    elif case == "expired":
        headers = _bearer(_encode_token(user_id, exp_offset=-3600))
    elif case == "wrong-key":
        headers = _bearer(_encode_token(user_id, secret=OTHER_JWT_SECRET))
    else:  # alg-none
        headers = _bearer(_alg_none_token(user_id))

    response = client.get("/api/auth/me", headers=headers)

    assert response.status_code == 401, response.text
    detail = response.json()["detail"]
    assert set(detail) == {"code", "message"}
    assert detail["code"] == "TOKEN_INVALID"
    assert isinstance(detail["message"], str) and detail["message"]


def test_me_rejects_valid_token_for_deleted_user(client):
    registered = _register_ok(client, email="deleted@example.com")
    user_id = registered["user"]["id"]

    with db.session_scope() as session:
        user = session.get(db.User, user_id)
        assert user is not None
        session.delete(user)

    response = client.get(
        "/api/auth/me", headers=_bearer(registered["access_token"])
    )

    assert response.status_code == 401, response.text
    detail = response.json()["detail"]
    assert set(detail) == {"code", "message"}
    assert detail["code"] == "TOKEN_INVALID"


# ---------------------------------------------------------------------------
# Limitation des tentatives de connexion
# ---------------------------------------------------------------------------


def test_login_rate_limited_after_five_failures(client):
    _register_ok(client, email="limited@example.com")
    headers = {"X-Forwarded-For": "203.0.113.10"}

    for attempt in range(5):
        response = client.post(
            "/api/auth/login",
            headers=headers,
            json={"email": "limited@example.com", "password": "WrongPassword!1"},
        )
        assert response.status_code == 401, f"tentative {attempt + 1}: {response.text}"
        assert response.json()["detail"]["code"] == "INVALID_CREDENTIALS"

    blocked = client.post(
        "/api/auth/login",
        headers=headers,
        json={"email": "limited@example.com", "password": "WrongPassword!1"},
    )
    assert blocked.status_code == 429, blocked.text
    detail = blocked.json()["detail"]
    assert set(detail) == {"code", "message"}
    assert detail["code"] == "RATE_LIMITED"
    assert isinstance(detail["message"], str) and detail["message"]

    # Même avec le bon mot de passe, la clé (IP, e-mail) reste bloquée.
    blocked_with_valid_password = client.post(
        "/api/auth/login",
        headers=headers,
        json={"email": "limited@example.com", "password": VALID_PASSWORD},
    )
    assert blocked_with_valid_password.status_code == 429
    assert (
        blocked_with_valid_password.json()["detail"]["code"] == "RATE_LIMITED"
    )


def test_login_rate_limit_isolated_by_email_and_ip(client):
    _register_ok(client, email="first@example.com")
    _register_ok(client, email="second@example.com")
    headers_a = {"X-Forwarded-For": "198.51.100.1"}

    for _ in range(5):
        response = client.post(
            "/api/auth/login",
            headers=headers_a,
            json={"email": "first@example.com", "password": "WrongPassword!1"},
        )
        assert response.status_code == 401, response.text

    blocked = client.post(
        "/api/auth/login",
        headers=headers_a,
        json={"email": "first@example.com", "password": VALID_PASSWORD},
    )
    assert blocked.status_code == 429, blocked.text

    other_email = client.post(
        "/api/auth/login",
        headers=headers_a,
        json={"email": "second@example.com", "password": VALID_PASSWORD},
    )
    assert other_email.status_code == 200, other_email.text

    other_ip = client.post(
        "/api/auth/login",
        headers={"X-Forwarded-For": "198.51.100.2"},
        json={"email": "first@example.com", "password": VALID_PASSWORD},
    )
    assert other_ip.status_code == 200, other_ip.text


def test_login_rate_limit_uses_last_x_forwarded_for_value(client):
    _register_ok(client, email="xff@example.com")

    for _ in range(5):
        response = client.post(
            "/api/auth/login",
            headers={"X-Forwarded-For": "9.9.9.9, 2.2.2.2"},
            json={"email": "xff@example.com", "password": "WrongPassword!1"},
        )
        assert response.status_code == 401, response.text

    same_last_value = client.post(
        "/api/auth/login",
        headers={"X-Forwarded-For": "8.8.8.8, 2.2.2.2"},
        json={"email": "xff@example.com", "password": "WrongPassword!1"},
    )
    assert same_last_value.status_code == 429, same_last_value.text
    assert same_last_value.json()["detail"]["code"] == "RATE_LIMITED"

    different_last_value = client.post(
        "/api/auth/login",
        headers={"X-Forwarded-For": "9.9.9.9, 4.4.4.4"},
        json={"email": "xff@example.com", "password": "WrongPassword!1"},
    )
    assert different_last_value.status_code == 401, different_last_value.text
    assert different_last_value.json()["detail"]["code"] == "INVALID_CREDENTIALS"


# ---------------------------------------------------------------------------
# Limitation des inscriptions (X-Real-IP prioritaire)
# ---------------------------------------------------------------------------


def _post_register(client: TestClient, email: str, headers: dict[str, str] | None = None):
    return client.post(
        "/api/auth/register",
        headers=headers,
        json={
            "email": email,
            "password": VALID_PASSWORD,
            "display_name": "Audit",
        },
    )


def test_register_rate_limited_after_five_from_same_ip(client):
    headers = {"X-Real-IP": "203.0.113.10"}

    for index in range(5):
        response = _post_register(client, f"limit{index}@example.com", headers)
        assert response.status_code == 201, f"inscription {index + 1}: {response.text}"

    blocked = _post_register(client, "limit-sixth@example.com", headers)

    assert blocked.status_code == 429, blocked.text
    detail = blocked.json()["detail"]
    assert set(detail) == {"code", "message"}
    assert detail["code"] == "RATE_LIMITED"
    assert isinstance(detail["message"], str) and detail["message"]


def test_register_rate_limit_isolated_by_ip(client):
    blocked_headers = {"X-Real-IP": "203.0.113.10"}
    for index in range(5):
        response = _post_register(client, f"blocked{index}@example.com", blocked_headers)
        assert response.status_code == 201, response.text

    blocked = _post_register(client, "blocked-sixth@example.com", blocked_headers)
    assert blocked.status_code == 429, blocked.text

    other_ip = _post_register(
        client,
        "other-ip@example.com",
        {"X-Real-IP": "203.0.113.11"},
    )
    assert other_ip.status_code == 201, other_ip.text


def test_register_rate_limit_prefers_x_real_ip_over_forwarded_for(client):
    real_ip_headers = {"X-Real-IP": "203.0.113.20"}

    for index in range(5):
        response = _post_register(
            client,
            f"real-ip{index}@example.com",
            {**real_ip_headers, "X-Forwarded-For": f"198.51.100.{index + 1}"},
        )
        assert response.status_code == 201, response.text

    # Même X-Real-IP avec un X-Forwarded-For neuf : toujours bloqué.
    blocked = _post_register(
        client,
        "real-ip-sixth@example.com",
        {**real_ip_headers, "X-Forwarded-For": "198.51.100.200"},
    )
    assert blocked.status_code == 429, blocked.text
    assert blocked.json()["detail"]["code"] == "RATE_LIMITED"

    # X-Real-IP différent réutilisant le XFF de la première requête : autorisé.
    allowed = _post_register(
        client,
        "real-ip-other@example.com",
        {"X-Real-IP": "203.0.113.21", "X-Forwarded-For": "198.51.100.1"},
    )
    assert allowed.status_code == 201, allowed.text


def test_register_rate_limited_response_is_identical_for_existing_and_new_email(client):
    headers = {"X-Real-IP": "203.0.113.30"}
    existing_email = "already.there@example.com"

    for index in range(5):
        email = existing_email if index == 0 else f"filler{index}@example.com"
        response = _post_register(client, email, headers)
        assert response.status_code == 201, response.text

    existing = _post_register(client, existing_email, headers)
    new = _post_register(client, "brand.new@example.com", headers)

    assert existing.status_code == 429, existing.text
    assert new.status_code == 429, new.text
    assert existing.content == new.content
    assert existing.json() == new.json()
    assert existing.json()["detail"]["code"] == "RATE_LIMITED"


# ---------------------------------------------------------------------------
# Sécurité, non-régression et CORS
# ---------------------------------------------------------------------------


def test_password_and_hash_never_appear_in_responses_and_hash_is_argon2(client):
    email = "security@example.com"
    password = "VerySecretPassword!42"

    register_response = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "display_name": "Sec"},
    )
    assert register_response.status_code == 201, register_response.text
    registered = register_response.json()

    login_response = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )
    assert login_response.status_code == 200, login_response.text

    me_response = client.get(
        "/api/auth/me", headers=_bearer(registered["access_token"])
    )
    assert me_response.status_code == 200, me_response.text

    failed_login_response = client.post(
        "/api/auth/login",
        json={"email": email, "password": "WrongPassword!42"},
    )
    assert failed_login_response.status_code == 401, failed_login_response.text

    with db.session_scope() as session:
        user = session.get(db.User, registered["user"]["id"])
        assert user is not None
        stored_hash = user.password_hash

    assert stored_hash.startswith("$argon2")
    for response in (
        register_response,
        login_response,
        me_response,
        failed_login_response,
    ):
        assert password not in response.text
        assert stored_hash not in response.text
        assert "password_hash" not in response.text


def test_competitions_endpoint_returns_free_plan_competitions(client):
    response = client.get("/api/competitions")

    assert response.status_code == 200, response.text
    competitions = response.json()
    assert isinstance(competitions, list)

    codes = [competition["code"] for competition in competitions]
    assert set(codes) == {"PL", "DED", "PD", "SA", "BL1", "FL1", "CL"}
    assert {"SD", "SB", "BL2", "FL2", "EL", "ECL"}.isdisjoint(codes)
    assert len(codes) == len(set(codes))
    assert {"PL", "FL1", "PD", "BL1", "SA"}.issubset(codes)
    for competition in competitions:
        assert set(competition) == {"code", "id", "name", "country"}


def test_cors_preflight_allows_post_for_production_origin(client):
    response = client.options(
        "/api/auth/login",
        headers={
            "Origin": PROD_ORIGIN,
            "Access-Control-Request-Method": "POST",
        },
    )

    assert response.status_code in {200, 204}, response.text
    assert response.headers.get("access-control-allow-origin") == PROD_ORIGIN
    allow_methods = response.headers.get("access-control-allow-methods", "")
    assert "POST" in allow_methods, allow_methods
