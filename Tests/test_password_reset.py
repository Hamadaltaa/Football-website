"""Tests de la réinitialisation de mot de passe Pitchside (sans réseau réel)."""

from __future__ import annotations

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
VALID_PASSWORD = "CorrectHorse!123"
NEW_PASSWORD = "BrandNewHorse!456"
ANOTHER_PASSWORD = "AnotherNewHorse!789"
PROD_ORIGIN = "https://hamadaltaa.github.io"
RELAY_URL = "https://relay.example.test/send-reset"
RELAY_SECRET = "relay-test-secret-0123456789abcdefghijklmnopqrstuvwxyz"

# Configuration obligatoire AVANT l'import de main, comme dans test_auth.py.
# Le relais mail est volontairement absent par défaut : chaque test le pose
# ou le retire via monkeypatch selon le scénario testé.
os.environ["APP_ENV"] = "test"
os.environ["JWT_SECRET"] = TEST_JWT_SECRET
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["CORS_ORIGINS"] = (
    f"{PROD_ORIGIN},http://localhost:5500,http://127.0.0.1:5500"
)

import httpx  # noqa: E402
import jwt  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import auth  # noqa: E402
import db  # noqa: E402
import main  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    database_path = tmp_path / "pitchside_password_reset_test.db"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_path.as_posix()}")
    monkeypatch.setattr(main, "APP_ENV", "test")
    # Le relais mail est retiré par défaut ; les tests concernés le configurent.
    monkeypatch.delenv("MAIL_RELAY_URL", raising=False)
    monkeypatch.delenv("MAIL_RELAY_SECRET", raising=False)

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


def _configure_relay(monkeypatch) -> None:
    monkeypatch.setenv("MAIL_RELAY_URL", RELAY_URL)
    monkeypatch.setenv("MAIL_RELAY_SECRET", RELAY_SECRET)


def _install_httpx_mock(monkeypatch, *, mode: str = "ok") -> list[httpx.Request]:
    """Remplace auth.httpx.AsyncClient par un client sans réseau réel.

    Retourne la liste des requêtes captées. Les tâches de fond FastAPI
    s'exécutent de façon synchrone avec TestClient avant le retour de la réponse.
    """
    real_async_client = httpx.AsyncClient
    requests_seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(request)
        if mode == "raise":
            raise httpx.ConnectError("boom")
        if mode == "not-ok":
            return httpx.Response(200, json={"ok": False})
        return httpx.Response(200, json={"ok": True})

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr(auth.httpx, "AsyncClient", factory)
    return requests_seen


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _assert_error_detail(response, status_code: int, code: str) -> None:
    assert response.status_code == status_code, response.text
    body = response.json()
    assert set(body) == {"detail"}
    detail = body["detail"]
    assert isinstance(detail, dict)
    assert set(detail) == {"code", "message"}
    assert detail["code"] == code
    assert isinstance(detail["message"], str) and detail["message"]


def _register_ok(
    client: TestClient,
    email: str,
    password: str = VALID_PASSWORD,
    display_name: str = "Reset",
) -> dict:
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "display_name": display_name},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _forgot(
    client: TestClient,
    email: str,
    *,
    lang: str | None = None,
    headers: dict[str, str] | None = None,
):
    payload: dict[str, str] = {"email": email}
    if lang is not None:
        payload["lang"] = lang
    return client.post("/api/auth/forgot", json=payload, headers=headers)


def _password_hash(user_id: int) -> str:
    with db.session_scope() as session:
        user = session.get(db.User, user_id)
        assert user is not None
        return user.password_hash


def _reset_token(
    user_id: int,
    *,
    password_hash: str | None = None,
    secret: str | None = None,
    exp_offset: int = 1800,
    sub: str | None = None,
) -> str:
    """Construit un jeton de réinitialisation HS256 (sub = id utilisateur)."""
    if password_hash is None:
        password_hash = _password_hash(user_id)
    signing_key = (
        secret
        if secret is not None
        else auth._derive_password_reset_key(password_hash)
    )
    now = int(time.time())
    payload = {
        "sub": str(user_id) if sub is None else sub,
        "exp": now + exp_offset,
    }
    return jwt.encode(payload, signing_key, algorithm="HS256")


# ---------------------------------------------------------------------------
# /api/auth/forgot
# ---------------------------------------------------------------------------


def test_forgot_returns_identical_202_for_known_and_unknown_and_sends_only_for_known(
    client, monkeypatch
):
    _configure_relay(monkeypatch)
    requests_seen = _install_httpx_mock(monkeypatch)
    registered = _register_ok(client, email="known.reset@example.com")

    unknown = _forgot(client, "unknown.reset@example.com")
    assert unknown.status_code == 202, unknown.text
    assert unknown.json() == {"ok": True}
    assert requests_seen == []

    known = _forgot(client, "known.reset@example.com")
    assert known.status_code == 202, known.text
    assert known.json() == {"ok": True}
    # Réponse strictement identique pour un compte existant ou inconnu.
    assert known.content == unknown.content

    assert len(requests_seen) == 1
    sent = requests_seen[0]
    assert sent.method == "POST"
    assert str(sent.url) == RELAY_URL
    payload = json.loads(sent.content)
    assert set(payload) == {"secret", "to", "token", "lang"}
    assert payload["secret"] == RELAY_SECRET
    assert payload["to"] == "known.reset@example.com"
    # Langue par défaut : fr.
    assert payload["lang"] == "fr"

    decoded = jwt.decode(payload["token"], options={"verify_signature": False})
    assert decoded["sub"] == str(registered["user"]["id"])
    assert isinstance(decoded.get("exp"), int)


@pytest.mark.parametrize(
    ("relay_url", "relay_secret"),
    [
        pytest.param(None, None, id="both-absent"),
        pytest.param(None, RELAY_SECRET, id="url-absent"),
        pytest.param(RELAY_URL, None, id="secret-absent"),
        pytest.param("", RELAY_SECRET, id="url-empty"),
        pytest.param(RELAY_URL, "", id="secret-empty"),
    ],
)
def test_forgot_returns_503_when_relay_is_not_configured(
    client, monkeypatch, relay_url, relay_secret
):
    if relay_url is not None:
        monkeypatch.setenv("MAIL_RELAY_URL", relay_url)
    if relay_secret is not None:
        monkeypatch.setenv("MAIL_RELAY_SECRET", relay_secret)
    requests_seen = _install_httpx_mock(monkeypatch)

    response = _forgot(client, "nobody@example.com")

    _assert_error_detail(response, 503, "MAIL_UNAVAILABLE")
    assert requests_seen == []
    # Le contrôle d'infrastructure passe avant toute limitation.
    with auth._rate_limit_lock:
        assert auth._login_failures == {}


def test_forgot_rate_limits_sixth_request_from_same_ip(client, monkeypatch):
    _configure_relay(monkeypatch)
    _install_httpx_mock(monkeypatch)
    headers = {"X-Real-IP": "203.0.113.77"}

    # E-mails distincts pour ne pas atteindre le quota par e-mail.
    for index in range(5):
        response = _forgot(
            client,
            f"ip.limit.{index}@example.com",
            headers=headers,
        )
        assert response.status_code == 202, f"appel {index + 1}: {response.text}"
        assert response.json() == {"ok": True}

    blocked = _forgot(client, "ip.limit.sixth@example.com", headers=headers)
    _assert_error_detail(blocked, 429, "RATE_LIMITED")

    other_ip = _forgot(
        client,
        "ip.limit.other@example.com",
        headers={"X-Real-IP": "203.0.113.78"},
    )
    assert other_ip.status_code == 202, other_ip.text


def test_forgot_fourth_request_for_same_email_is_silent_202_without_send(
    client, monkeypatch
):
    _configure_relay(monkeypatch)
    requests_seen = _install_httpx_mock(monkeypatch)
    _register_ok(client, email="quota.reset@example.com")
    headers = {"X-Real-IP": "203.0.113.88"}

    for index in range(3):
        response = _forgot(client, "quota.reset@example.com", headers=headers)
        assert response.status_code == 202, f"appel {index + 1}: {response.text}"
        assert response.json() == {"ok": True}
        assert len(requests_seen) == index + 1

    fourth = _forgot(client, "quota.reset@example.com", headers=headers)
    assert fourth.status_code == 202, fourth.text
    assert fourth.json() == {"ok": True}
    # Le 4e appel est silencieux : aucun nouvel envoi.
    assert len(requests_seen) == 3
    # ... mais il consomme quand même le quota IP.
    with auth._rate_limit_lock:
        assert len(auth._login_failures[("forgot_ip", "203.0.113.88")]) == 4
        assert len(auth._login_failures[("forgot_email", "quota.reset@example.com")]) == 3


@pytest.mark.parametrize("mode", ["raise", "not-ok"])
def test_forgot_still_returns_202_when_relay_fails(client, monkeypatch, mode):
    _configure_relay(monkeypatch)
    requests_seen = _install_httpx_mock(monkeypatch, mode=mode)
    _register_ok(client, email="relay.failure@example.com")

    response = _forgot(client, "relay.failure@example.com", lang="en")

    assert response.status_code == 202, response.text
    assert response.json() == {"ok": True}
    # La tentative d'envoi a bien eu lieu même si le relais échoue.
    assert len(requests_seen) == 1


# ---------------------------------------------------------------------------
# /api/auth/reset
# ---------------------------------------------------------------------------


def test_reset_password_succeeds_then_new_password_logs_in_and_old_password_fails(
    client,
):
    registered = _register_ok(
        client,
        email="reset.ok@example.com",
        password=VALID_PASSWORD,
        display_name="Reset User",
    )
    user_id = registered["user"]["id"]
    token = _reset_token(user_id)

    reset_response = client.post(
        "/api/auth/reset",
        json={"token": token, "password": NEW_PASSWORD},
    )
    assert reset_response.status_code == 204, reset_response.text
    assert reset_response.content == b""

    new_login = client.post(
        "/api/auth/login",
        json={"email": "reset.ok@example.com", "password": NEW_PASSWORD},
    )
    assert new_login.status_code == 200, new_login.text
    login_data = new_login.json()
    assert set(login_data) == {"access_token", "token_type", "user"}
    assert isinstance(login_data["access_token"], str) and login_data["access_token"]
    assert login_data["token_type"] == "bearer"
    assert login_data["user"] == registered["user"]

    old_login = client.post(
        "/api/auth/login",
        json={"email": "reset.ok@example.com", "password": VALID_PASSWORD},
    )
    _assert_error_detail(old_login, 401, "INVALID_CREDENTIALS")


def test_reset_reused_token_returns_400_reset_invalid(client):
    registered = _register_ok(client, email="reuse.reset@example.com")
    token = _reset_token(registered["user"]["id"])

    first = client.post(
        "/api/auth/reset",
        json={"token": token, "password": NEW_PASSWORD},
    )
    assert first.status_code == 204, first.text

    reused = client.post(
        "/api/auth/reset",
        json={"token": token, "password": ANOTHER_PASSWORD},
    )
    _assert_error_detail(reused, 400, "RESET_INVALID")


def test_reset_expired_token_returns_400_reset_invalid(client):
    registered = _register_ok(client, email="expired.reset@example.com")
    token = _reset_token(registered["user"]["id"], exp_offset=-60)

    response = client.post(
        "/api/auth/reset",
        json={"token": token, "password": NEW_PASSWORD},
    )

    _assert_error_detail(response, 400, "RESET_INVALID")


@pytest.mark.parametrize(
    "secret_source",
    ["jwt-secret", "bogus-key"],
)
def test_reset_forged_token_returns_400_reset_invalid(client, secret_source):
    registered = _register_ok(client, email="forged.reset@example.com")
    if secret_source == "jwt-secret":
        # Le secret JWT principal ne doit jamais signer un jeton de reset.
        signing_secret = auth._get_jwt_secret()
    else:
        signing_secret = "cle-bidon-pour-jeton-de-reset-0123456789"
    token = _reset_token(
        registered["user"]["id"],
        secret=signing_secret,
    )

    response = client.post(
        "/api/auth/reset",
        json={"token": token, "password": NEW_PASSWORD},
    )

    _assert_error_detail(response, 400, "RESET_INVALID")


def test_reset_token_with_overlong_subject_returns_400_reset_invalid(client):
    registered = _register_ok(client, email="longsub.reset@example.com")
    token = _reset_token(
        registered["user"]["id"],
        sub="999999999999999999999",
    )

    response = client.post(
        "/api/auth/reset",
        json={"token": token, "password": NEW_PASSWORD},
    )

    _assert_error_detail(response, 400, "RESET_INVALID")


def test_me_rejects_password_reset_token_with_401_token_invalid(client):
    registered = _register_ok(client, email="me.reset@example.com")
    token = _reset_token(registered["user"]["id"])

    response = client.get("/api/auth/me", headers=_bearer(token))

    _assert_error_detail(response, 401, "TOKEN_INVALID")


def test_reset_short_password_returns_422_validation_format(client):
    registered = _register_ok(client, email="short.reset@example.com")
    token = _reset_token(registered["user"]["id"])

    response = client.post(
        "/api/auth/reset",
        json={"token": token, "password": "1234567"},
    )

    assert response.status_code == 422, response.text
    body = response.json()
    assert set(body) == {"detail"}
    detail = body["detail"]
    assert isinstance(detail, dict)
    assert set(detail) == {"code", "message"}
    assert detail["code"] == "VALIDATION"
    assert isinstance(detail["message"], str) and detail["message"]
