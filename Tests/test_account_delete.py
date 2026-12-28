"""Tests de la suppression de compte Pitchside (POST /api/auth/delete).

Réutilise exactement la méthode de configuration de Tests/test_auth.py :
variables d'environnement avant l'import de main, SQLite temporaire dans
tmp_path, TestClient dans un « with », réinitialisation de la limitation
des tentatives. Aucun réseau, aucune vraie API de scores.
"""

from __future__ import annotations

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
from sqlalchemy import select  # noqa: E402

import auth  # noqa: E402
import db  # noqa: E402
import main  # noqa: E402


@pytest.fixture()
def client(tmp_path, monkeypatch):
    database_path = tmp_path / "pitchside_delete_test.db"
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


def _tampered_token(valid_token: str) -> str:
    header_part, payload_part, signature = valid_token.split(".")
    replacement = "A" if signature[0] != "A" else "B"
    return ".".join([header_part, payload_part, replacement + signature[1:]])


def _expect_token_invalid(response) -> None:
    assert response.status_code == 401, response.text
    detail = response.json()["detail"]
    assert set(detail) == {"code", "message"}
    assert detail["code"] == "TOKEN_INVALID"
    assert isinstance(detail["message"], str) and detail["message"]


def _delete(client: TestClient, token: str, password: str = VALID_PASSWORD):
    return client.post(
        "/api/auth/delete",
        headers=_bearer(token),
        json={"password": password},
    )


def _put_favorites(client: TestClient, token: str, teams, competitions) -> None:
    response = client.put(
        "/api/favorites",
        headers=_bearer(token),
        json={"teams": teams, "competitions": competitions},
    )
    assert response.status_code == 200, response.text


def _user_exists(user_id: int) -> bool:
    with db.session_scope() as session:
        return session.get(db.User, user_id) is not None


def _favorite_user_ids() -> list[int]:
    with db.session_scope() as session:
        return list(session.scalars(select(db.UserFavorite.user_id)).all())


# ---------------------------------------------------------------------------
# 1. Suppression réussie : 204, compte et favoris supprimés
# ---------------------------------------------------------------------------


def test_delete_account_success_removes_account_and_favorites(client):
    registered = _register_ok(client, email="delete.ok@example.com")
    token = registered["access_token"]
    user_id = registered["user"]["id"]

    _put_favorites(
        client,
        token,
        teams=[{"id": 42, "name": "Paris"}],
        competitions=["PL", "CL"],
    )

    # Le compte et ses favoris (1 équipe + 2 compétitions) existent avant.
    assert _user_exists(user_id)
    assert _favorite_user_ids() == [user_id, user_id, user_id]

    response = _delete(client, token)

    assert response.status_code == 204, response.text
    assert response.content == b""

    # Compte ET favoris supprimés en base.
    assert _user_exists(user_id) is False
    assert _favorite_user_ids() == []

    # Le jeton ne fonctionne plus.
    me_response = client.get("/api/auth/me", headers=_bearer(token))
    _expect_token_invalid(me_response)


# ---------------------------------------------------------------------------
# 2. Les favoris d'un autre compte restent intacts
# ---------------------------------------------------------------------------


def test_delete_account_keeps_other_users_favorites(client):
    a = _register_ok(client, email="victim@example.com", display_name="Victim")
    b = _register_ok(client, email="other@example.com", display_name="Other")
    token_a = a["access_token"]
    token_b = b["access_token"]
    user_a_id = a["user"]["id"]
    user_b_id = b["user"]["id"]

    _put_favorites(
        client,
        token_a,
        teams=[{"id": 1, "name": "Team A"}],
        competitions=["PL"],
    )
    _put_favorites(
        client,
        token_b,
        teams=[{"id": 2, "name": "Team B"}],
        competitions=["DED", "SA"],
    )

    response = _delete(client, token_a)
    assert response.status_code == 204, response.text

    # Le compte A et ses favoris sont partis ; seuls ceux de B restent
    # (1 équipe + 2 compétitions).
    assert _user_exists(user_a_id) is False
    assert _favorite_user_ids() == [user_b_id, user_b_id, user_b_id]

    # Le compte B et ses favoris sont intacts.
    assert _user_exists(user_b_id) is True
    favorites_b = client.get("/api/favorites", headers=_bearer(token_b))
    assert favorites_b.status_code == 200, favorites_b.text
    assert favorites_b.json() == {
        "favorites": {
            "teams": [{"id": 2, "name": "Team B"}],
            "competitions": ["DED", "SA"],
        }
    }


# ---------------------------------------------------------------------------
# 3. Authentification requise : sans jeton ou jeton invalide -> 401
# ---------------------------------------------------------------------------


def test_delete_account_without_token_returns_401(client):
    _register_ok(client, email="no.token@example.com")

    response = client.post(
        "/api/auth/delete",
        json={"password": VALID_PASSWORD},
    )
    _expect_token_invalid(response)


@pytest.mark.parametrize(
    "case",
    ["missing", "tampered", "expired", "wrong-key"],
)
def test_delete_account_rejects_invalid_tokens(client, case):
    registered = _register_ok(client, email="tokens@example.com")
    user_id = registered["user"]["id"]
    valid_token = registered["access_token"]

    if case == "missing":
        headers: dict[str, str] = {}
    elif case == "tampered":
        headers = _bearer(_tampered_token(valid_token))
    elif case == "expired":
        headers = _bearer(_encode_token(user_id, exp_offset=-3600))
    else:  # wrong-key
        headers = _bearer(_encode_token(user_id, secret=OTHER_JWT_SECRET))

    response = client.post(
        "/api/auth/delete",
        headers=headers,
        json={"password": VALID_PASSWORD},
    )
    _expect_token_invalid(response)

    # Le compte n'a pas été supprimé.
    assert _user_exists(user_id) is True


# ---------------------------------------------------------------------------
# 4. Mauvais mot de passe -> 403 INVALID_PASSWORD, compte intact
# ---------------------------------------------------------------------------


def test_delete_account_wrong_password_returns_403_and_keeps_account(client):
    email = "wrong.password@example.com"
    registered = _register_ok(client, email=email)
    token = registered["access_token"]
    user_id = registered["user"]["id"]

    _put_favorites(
        client,
        token,
        teams=[{"id": 7, "name": "Keep Me"}],
        competitions=["PD"],
    )

    response = _delete(client, token, password="WrongPassword!1")

    assert response.status_code == 403, response.text
    body = response.json()
    assert set(body) == {"detail"}
    detail = body["detail"]
    assert isinstance(detail, dict)
    assert set(detail) == {"code", "message"}
    assert detail["code"] == "INVALID_PASSWORD"
    assert isinstance(detail["message"], str) and detail["message"]

    # Compte, favoris (1 équipe + 1 compétition) et session restent intacts.
    assert _user_exists(user_id) is True
    assert _favorite_user_ids() == [user_id, user_id]
    me_response = client.get("/api/auth/me", headers=_bearer(token))
    assert me_response.status_code == 200, me_response.text
    login_response = client.post(
        "/api/auth/login",
        json={"email": email, "password": VALID_PASSWORD},
    )
    assert login_response.status_code == 200, login_response.text
    favorites = client.get("/api/favorites", headers=_bearer(token))
    assert favorites.status_code == 200, favorites.text
    assert favorites.json() == {
        "favorites": {
            "teams": [{"id": 7, "name": "Keep Me"}],
            "competitions": ["PD"],
        }
    }


# ---------------------------------------------------------------------------
# 5. Limitation des tentatives : 5 échecs autorisés, 6e essai -> 429
# ---------------------------------------------------------------------------


def test_delete_account_rate_limited_after_five_wrong_passwords(client):
    registered = _register_ok(client, email="limited.delete@example.com")
    token = registered["access_token"]
    user_id = registered["user"]["id"]

    for attempt in range(5):
        response = _delete(client, token, password="WrongPassword!1")
        assert response.status_code == 403, (
            f"tentative {attempt + 1}: {response.text}"
        )
        assert response.json()["detail"]["code"] == "INVALID_PASSWORD"

    blocked = _delete(client, token, password="WrongPassword!1")
    assert blocked.status_code == 429, blocked.text
    detail = blocked.json()["detail"]
    assert set(detail) == {"code", "message"}
    assert detail["code"] == "RATE_LIMITED"
    assert isinstance(detail["message"], str) and detail["message"]

    # Même avec le bon mot de passe, la clé reste bloquée et le compte survit.
    blocked_with_valid_password = _delete(client, token, password=VALID_PASSWORD)
    assert blocked_with_valid_password.status_code == 429
    assert (
        blocked_with_valid_password.json()["detail"]["code"] == "RATE_LIMITED"
    )
    assert _user_exists(user_id) is True


# ---------------------------------------------------------------------------
# 6. Après suppression : /me -> 401, login -> 401, réinscription -> 201
# ---------------------------------------------------------------------------


def test_delete_account_then_me_login_401_and_reregister_201(client):
    email = "reregister@example.com"
    registered = _register_ok(client, email=email)
    token = registered["access_token"]

    response = _delete(client, token)
    assert response.status_code == 204, response.text

    me_response = client.get("/api/auth/me", headers=_bearer(token))
    _expect_token_invalid(me_response)

    login_response = client.post(
        "/api/auth/login",
        json={"email": email, "password": VALID_PASSWORD},
    )
    assert login_response.status_code == 401, login_response.text
    login_detail = login_response.json()["detail"]
    assert set(login_detail) == {"code", "message"}
    assert login_detail["code"] == "INVALID_CREDENTIALS"
    assert isinstance(login_detail["message"], str) and login_detail["message"]

    # Réinscription avec le même e-mail autorisée (l'ancien compte est parti).
    # SQLite peut réattribuer le même id : on vérifie le compte recréé, pas l'id.
    reregistered = _register_ok(
        client, email=email, display_name="Reborn"
    )
    assert reregistered["user"]["email"] == email
    assert reregistered["user"]["display_name"] == "Reborn"
    with db.session_scope() as session:
        recreated = session.get(db.User, reregistered["user"]["id"])
        assert recreated is not None
        assert recreated.email == email
        assert recreated.password_hash.startswith("$argon2")
