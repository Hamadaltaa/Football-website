"""Tests de la mise à jour du pseudo Pitchside (POST /api/auth/profile).

Réutilise exactement la méthode de configuration de Tests/test_account_delete.py :
variables d'environnement avant l'import de main, SQLite temporaire dans
tmp_path, TestClient dans un « with », réinitialisation de la limitation
des tentatives. Aucun réseau, aucune vraie API de scores.
"""

from __future__ import annotations

import logging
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
    database_path = tmp_path / "pitchside_profile_test.db"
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
    pv: str | None = None,
) -> str:
    now = int(time.time())
    payload: dict[str, object] = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + exp_offset,
    }
    if pv is not None:
        payload["pv"] = pv
    return jwt.encode(payload, secret, algorithm="HS256")


def _password_version(token: str) -> str:
    payload = jwt.decode(token, options={"verify_signature": False})
    pv = payload.get("pv")
    assert isinstance(pv, str) and pv
    return pv


def _tampered_token(valid_token: str) -> str:
    header_part, payload_part, signature = valid_token.split(".")
    replacement = "A" if signature[0] != "A" else "B"
    return ".".join([header_part, payload_part, replacement + signature[1:]])


def _expect_token_invalid(response) -> None:
    assert response.status_code == 401, response.text
    body = response.json()
    assert set(body) == {"detail"}
    detail = body["detail"]
    assert isinstance(detail, dict)
    assert set(detail) == {"code", "message"}
    assert detail["code"] == "TOKEN_INVALID"
    assert isinstance(detail["message"], str) and detail["message"]


def _expect_validation_error(response) -> None:
    assert response.status_code == 422, response.text
    body = response.json()
    assert set(body) == {"detail"}
    detail = body["detail"]
    assert isinstance(detail, dict)
    assert set(detail) == {"code", "message"}
    assert detail["code"] == "VALIDATION"
    assert isinstance(detail["message"], str) and detail["message"]


def _expect_rate_limited(response) -> None:
    assert response.status_code == 429, response.text
    body = response.json()
    assert set(body) == {"detail"}
    detail = body["detail"]
    assert isinstance(detail, dict)
    assert set(detail) == {"code", "message"}
    assert detail["code"] == "RATE_LIMITED"
    assert isinstance(detail["message"], str) and detail["message"]


def _profile(
    client: TestClient,
    headers: dict[str, str] | None,
    *,
    json: object = None,
    content: bytes | None = None,
):
    request_headers = dict(headers or {})
    if content is not None:
        request_headers["Content-Type"] = "application/json"
        return client.post(
            "/api/auth/profile",
            headers=request_headers,
            content=content,
        )
    return client.post(
        "/api/auth/profile",
        headers=request_headers,
        json=json,
    )


def _update_profile(client: TestClient, token: str, display_name: object):
    return _profile(
        client,
        _bearer(token),
        json={"display_name": display_name},
    )


def _display_name_in_db(user_id: int) -> str | None:
    with db.session_scope() as session:
        user = session.get(db.User, user_id)
        assert user is not None
        return user.display_name


def _expect_user_payload(user: dict, *, user_id: int, email: str, display_name: str) -> None:
    assert set(user) == {"id", "email", "display_name"}
    assert user["id"] == user_id
    assert isinstance(user["id"], int)
    assert user["email"] == email
    assert user["display_name"] == display_name


# ---------------------------------------------------------------------------
# 1. Succès : pseudo nettoyé, réponse 200, /me et base mis à jour
# ---------------------------------------------------------------------------


def test_update_profile_success_strips_spaces_and_persists(client):
    email = "profile.ok@example.com"
    registered = _register_ok(client, email=email, display_name="Alice")
    token = registered["access_token"]
    user_id = registered["user"]["id"]

    response = _profile(
        client,
        _bearer(token),
        json={"display_name": "  Alice Updated  "},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"user"}
    _expect_user_payload(
        body["user"],
        user_id=user_id,
        email=email,
        display_name="Alice Updated",
    )

    me_response = client.get("/api/auth/me", headers=_bearer(token))
    assert me_response.status_code == 200, me_response.text
    me_body = me_response.json()
    assert set(me_body) == {"user"}
    _expect_user_payload(
        me_body["user"],
        user_id=user_id,
        email=email,
        display_name="Alice Updated",
    )

    assert _display_name_in_db(user_id) == "Alice Updated"


# ---------------------------------------------------------------------------
# 2. Authentification JWT AVANT validation du corps : 401 prioritaire sur 422
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("case", "body_kind"),
    [
        (case, body_kind)
        for case in ["missing", "tampered", "expired", "wrong-key"]
        for body_kind in ["invalid-field", "malformed-json"]
    ],
)
def test_update_profile_requires_valid_token_before_body_validation(
    client, case, body_kind
):
    email = "profile.token@example.com"
    registered = _register_ok(client, email=email, display_name="Alice")
    user_id = registered["user"]["id"]
    valid_token = registered["access_token"]
    pv = _password_version(valid_token)

    if case == "missing":
        headers: dict[str, str] = {}
    elif case == "tampered":
        headers = _bearer(_tampered_token(valid_token))
    elif case == "expired":
        headers = _bearer(
            _encode_token(user_id, exp_offset=-3600, pv=pv)
        )
    else:  # wrong-key
        headers = _bearer(
            _encode_token(user_id, secret=OTHER_JWT_SECRET, pv=pv)
        )

    if body_kind == "invalid-field":
        response = _profile(client, headers, json={"display_name": ""})
    else:
        response = _profile(client, headers, content=b"{not-json")

    # Le 401 a priorité : le corps invalide (qui donnerait 422) n'est pas évalué.
    _expect_token_invalid(response)

    # Le pseudo en base reste inchangé.
    assert _display_name_in_db(user_id) == "Alice"


# ---------------------------------------------------------------------------
# 3. Validation du pseudo : 422 VALIDATION, pseudo en base inchangé
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "payload"),
    [
        ("absent", {}),
        ("empty", {"display_name": ""}),
        ("spaces-only", {"display_name": "   "}),
        ("one-char", {"display_name": "A"}),
        ("thirty-one-chars", {"display_name": "A" * 31}),
        ("control-nul", {"display_name": "Ali\u0000ce"}),
        ("control-newline", {"display_name": "Ali\nce"}),
        ("bidi-rlm", {"display_name": "Ali\u200fce"}),
        ("bidi-rlo", {"display_name": "\u202eAli"}),
    ],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_update_profile_rejects_invalid_display_name(client, label, payload):
    registered = _register_ok(
        client, email="profile.invalid@example.com", display_name="Alice"
    )
    token = registered["access_token"]
    user_id = registered["user"]["id"]

    response = _profile(client, _bearer(token), json=payload)

    _expect_validation_error(response)

    # Le pseudo en base reste inchangé.
    assert _display_name_in_db(user_id) == "Alice"
    me_response = client.get("/api/auth/me", headers=_bearer(token))
    assert me_response.status_code == 200, me_response.text
    assert me_response.json()["user"]["display_name"] == "Alice"


# ---------------------------------------------------------------------------
# 4. Limitation : 10 tentatives autorisées, 11e -> 429 RATE_LIMITED
# ---------------------------------------------------------------------------


def test_update_profile_rate_limited_on_eleventh_attempt(client):
    email = "profile.limited@example.com"
    registered = _register_ok(client, email=email, display_name="Alice")
    token = registered["access_token"]
    user_id = registered["user"]["id"]

    for attempt in range(1, 11):
        name = f"Pseudo {attempt}"
        response = _update_profile(client, token, name)
        assert response.status_code == 200, (
            f"tentative {attempt}: {response.text}"
        )
        assert response.json()["user"]["display_name"] == name

    last_name = "Pseudo 10"
    assert _display_name_in_db(user_id) == last_name

    blocked = _update_profile(client, token, "Pseudo 11")
    _expect_rate_limited(blocked)

    # La limite garde la priorité sur une erreur de format du corps.
    blocked_bad_body = _profile(
        client, _bearer(token), json={"display_name": ""}
    )
    _expect_rate_limited(blocked_bad_body)

    # Le pseudo reste celui de la 10e mise à jour.
    assert _display_name_in_db(user_id) == last_name
    me_response = client.get("/api/auth/me", headers=_bearer(token))
    assert me_response.status_code == 200, me_response.text
    assert me_response.json()["user"]["display_name"] == last_name


# ---------------------------------------------------------------------------
# 5. Isolation entre comptes : un compte ne modifie que son propre pseudo
# ---------------------------------------------------------------------------


def test_update_profile_only_affects_own_account(client):
    a = _register_ok(client, email="profile.a@example.com", display_name="Alice")
    b = _register_ok(client, email="profile.b@example.com", display_name="Bob")
    token_a = a["access_token"]
    token_b = b["access_token"]
    user_a_id = a["user"]["id"]
    user_b_id = b["user"]["id"]
    email_b = b["user"]["email"]

    # Corps contenant l'id et l'email de B : champs en trop ignorés.
    response = _profile(
        client,
        _bearer(token_a),
        json={
            "display_name": "  Alice Bis  ",
            "id": user_b_id,
            "email": email_b,
            "user_id": user_b_id,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"user"}
    _expect_user_payload(
        body["user"],
        user_id=user_a_id,
        email=a["user"]["email"],
        display_name="Alice Bis",
    )

    # A ne modifie jamais B.
    assert _display_name_in_db(user_a_id) == "Alice Bis"
    assert _display_name_in_db(user_b_id) == "Bob"

    me_b = client.get("/api/auth/me", headers=_bearer(token_b))
    assert me_b.status_code == 200, me_b.text
    _expect_user_payload(
        me_b.json()["user"],
        user_id=user_b_id,
        email=email_b,
        display_name="Bob",
    )

    # B peut encore modifier son propre pseudo ; A reste intact.
    response_b = _profile(
        client,
        _bearer(token_b),
        json={"display_name": "Bob Nouveau"},
    )
    assert response_b.status_code == 200, response_b.text
    _expect_user_payload(
        response_b.json()["user"],
        user_id=user_b_id,
        email=email_b,
        display_name="Bob Nouveau",
    )
    assert _display_name_in_db(user_a_id) == "Alice Bis"
    assert _display_name_in_db(user_b_id) == "Bob Nouveau"


# ---------------------------------------------------------------------------
# 6. Journaux : ni le pseudo canari ni le jeton ne doivent apparaître
# ---------------------------------------------------------------------------


def test_update_profile_logs_do_not_leak_display_name_or_token(client, caplog):
    email = "profile.logs@example.com"
    registered = _register_ok(client, email=email, display_name="Alice")
    token = registered["access_token"]
    signature = token.split(".")[2]
    user_id = registered["user"]["id"]
    canary = "CanariPseudoUnique42"

    # L'inscription est hors de la fenêtre de capture : seules les requêtes
    # /profile nous intéressent ici.
    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="pitchside"):
        ok_response = _update_profile(client, token, canary)
        assert ok_response.status_code == 200, ok_response.text

        unauthorized = _profile(
            client,
            _bearer(_tampered_token(token)),
            json={"display_name": "Pirate"},
        )
        _expect_token_invalid(unauthorized)

        invalid = _update_profile(client, token, "A")
        _expect_validation_error(invalid)

    assert _display_name_in_db(user_id) == canary

    secrets = [canary, token, signature]
    for secret_value in secrets:
        assert secret_value not in caplog.text

    for record in caplog.records:
        message = record.getMessage()
        exc_text = record.exc_text or ""
        for secret_value in secrets:
            assert secret_value not in message, (
                f"Fuite dans le message du journal {record.name!r}: {message!r}"
            )
            assert secret_value not in exc_text, (
                f"Fuite dans exc_text du journal {record.name!r}: {exc_text!r}"
            )
