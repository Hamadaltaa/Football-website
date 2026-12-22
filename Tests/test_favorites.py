"""Tests des routes /api/favorites (sans réseau, sans vraie API de scores).

Réutilise exactement la méthode de configuration de Tests/test_auth.py :
variables d'environnement avant l'import de main, SQLite temporaire dans
tmp_path, TestClient dans un « with », réinitialisation de la limitation
des tentatives.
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
VALID_PASSWORD = "CorrectHorse!123"
PROD_ORIGIN = "https://hamadaltaa.github.io"

# Configuration obligatoire AVANT l'import de main.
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
    database_path = tmp_path / "pitchside_favorites_test.db"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_path.as_posix()}")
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


def _expect_validation(response) -> None:
    assert response.status_code == 422, response.text
    body = response.json()
    assert set(body) == {"detail"}
    detail = body["detail"]
    assert isinstance(detail, dict)
    assert set(detail) == {"code", "message"}
    assert detail["code"] == "VALIDATION"
    assert isinstance(detail["message"], str) and detail["message"]


# ---------------------------------------------------------------------------
# 1. Authentification requise (GET et PUT)
# ---------------------------------------------------------------------------


def test_favorites_get_requires_auth(client):
    response = client.get("/api/favorites")
    _expect_token_invalid(response)


def test_favorites_put_requires_auth(client):
    response = client.put("/api/favorites", json={})
    _expect_token_invalid(response)


def test_favorites_rejects_tampered_and_expired_tokens(client):
    registered = _register_ok(client, email="token@example.com")
    valid_token = registered["access_token"]
    user_id = registered["user"]["id"]

    cases = {
        "tampered": _bearer(_tampered_token(valid_token)),
        "expired": _bearer(_encode_token(user_id, exp_offset=-3600)),
        "wrong-key": _bearer(
            _encode_token(
                user_id, secret="wrong-secret-that-is-at-least-32-bytes-long"
            )
        ),
    }
    for name, headers in cases.items():
        response = client.get("/api/favorites", headers=headers)
        _expect_token_invalid(response)


# ---------------------------------------------------------------------------
# 2. GET pour un nouvel utilisateur
# ---------------------------------------------------------------------------


def test_get_favorites_empty_for_new_user(client):
    registered = _register_ok(client, email="new@example.com")
    response = client.get(
        "/api/favorites", headers=_bearer(registered["access_token"])
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "favorites": {"teams": [], "competitions": []}
    }


# ---------------------------------------------------------------------------
# 3. PUT avec 1 équipe et 2 compétitions ; ordre conservé ; corps identique au GET
# ---------------------------------------------------------------------------


def test_put_favorites_returns_saved_favorites_preserving_order(client):
    registered = _register_ok(client, email="order@example.com")
    headers = _bearer(registered["access_token"])

    put_payload = {
        "teams": [{"id": 42, "name": "Paris"}],
        "competitions": ["PL", "CL"],
    }
    response = client.put(
        "/api/favorites", headers=headers, json=put_payload
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "favorites": {
            "teams": [{"id": 42, "name": "Paris"}],
            "competitions": ["PL", "CL"],
        }
    }

    get_response = client.get("/api/favorites", headers=headers)
    assert get_response.status_code == 200, get_response.text
    assert get_response.json() == response.json()


# ---------------------------------------------------------------------------
# 4. PUT remplace tout (et ne fusionne pas)
# ---------------------------------------------------------------------------


def test_put_favorites_replaces_all(client):
    registered = _register_ok(client, email="replace@example.com")
    headers = _bearer(registered["access_token"])

    client.put(
        "/api/favorites",
        headers=headers,
        json={
            "teams": [{"id": 1, "name": "A"}],
            "competitions": ["PL"],
        },
    )
    client.put(
        "/api/favorites",
        headers=headers,
        json={
            "teams": [{"id": 2, "name": "B"}, {"id": 3, "name": "C"}],
            "competitions": ["DED", "SA"],
        },
    )

    response = client.get("/api/favorites", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "favorites": {
            "teams": [{"id": 2, "name": "B"}, {"id": 3, "name": "C"}],
            "competitions": ["DED", "SA"],
        }
    }


def test_put_favorites_empty_lists_clears(client):
    registered = _register_ok(client, email="clear@example.com")
    headers = _bearer(registered["access_token"])

    client.put(
        "/api/favorites",
        headers=headers,
        json={
            "teams": [{"id": 1, "name": "A"}],
            "competitions": ["PL"],
        },
    )
    response = client.put(
        "/api/favorites",
        headers=headers,
        json={"teams": [], "competitions": []},
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "favorites": {"teams": [], "competitions": []}
    }


# ---------------------------------------------------------------------------
# 5. Doublons supprimés côté serveur, ordre conservé
# ---------------------------------------------------------------------------


def test_put_favorites_removes_duplicates_preserving_order(client):
    registered = _register_ok(client, email="dup@example.com")
    headers = _bearer(registered["access_token"])

    response = client.put(
        "/api/favorites",
        headers=headers,
        json={
            "teams": [
                {"id": 5, "name": "First"},
                {"id": 5, "name": "Duplicate"},
                {"id": 7, "name": "Second"},
            ],
            "competitions": ["PL", "pl", "PL", "CL"],
        },
    )
    # "pl" est en minuscules -> 422 VALIDATION
    assert response.status_code == 422, response.text

    # Avec des codes valides mais des doublons
    response = client.put(
        "/api/favorites",
        headers=headers,
        json={
            "teams": [
                {"id": 5, "name": "First"},
                {"id": 5, "name": "Duplicate"},
                {"id": 7, "name": "Second"},
            ],
            "competitions": ["PL", "PL", "CL"],
        },
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "favorites": {
            "teams": [{"id": 5, "name": "First"}, {"id": 7, "name": "Second"}],
            "competitions": ["PL", "CL"],
        }
    }


# ---------------------------------------------------------------------------
# 6. Limites : 30 équipes / 20 compétitions acceptées ; 31 ou 21 -> 422
# ---------------------------------------------------------------------------


def test_put_favorites_at_limits(client):
    registered = _register_ok(client, email="limits@example.com")
    headers = _bearer(registered["access_token"])

    response = client.put(
        "/api/favorites",
        headers=headers,
        json={
            "teams": [{"id": i, "name": f"Team {i}"} for i in range(1, 31)],
            "competitions": ["PL", "DED", "PD", "SD", "SA", "SB", "BL1", "BL2", "FL1", "FL2",
                             "CL", "EL", "ECL"],
        },
    )
    assert response.status_code == 200, response.text


@pytest.mark.parametrize(
    "bad_payload",
    [
        pytest.param(
            {"teams": [{"id": i, "name": f"Team {i}"} for i in range(1, 32)], "competitions": []},
            id="31-teams",
        ),
        pytest.param(
            {"teams": [], "competitions": [f"C{i:02d}" for i in range(1, 22)]},
            id="21-competitions",
        ),
    ],
)
def test_put_favorites_over_limits_returns_422(client, bad_payload):
    registered = _register_ok(client, email="over@example.com")
    headers = _bearer(registered["access_token"])
    response = client.put("/api/favorites", headers=headers, json=bad_payload)
    _expect_validation(response)


# ---------------------------------------------------------------------------
# 7. Validation des champs (422 VALIDATION à chaque fois)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_payload",
    [
        pytest.param(
            {"teams": [{"id": 0, "name": "Team"}], "competitions": []},
            id="team-id-0",
        ),
        pytest.param(
            {"teams": [{"id": -5, "name": "Team"}], "competitions": []},
            id="team-id-negative",
        ),
        pytest.param(
            {"teams": [{"id": 2.5, "name": "Team"}], "competitions": []},
            id="team-id-decimal",
        ),
        pytest.param(
            {"teams": [{"id": "5", "name": "Team"}], "competitions": []},
            id="team-id-string",
        ),
        pytest.param(
            {"teams": [{"id": 1, "name": ""}], "competitions": []},
            id="team-name-empty",
        ),
        pytest.param(
            {"teams": [{"id": 1, "name": "a" * 81}], "competitions": []},
            id="team-name-81-chars",
        ),
        pytest.param(
            {"teams": [{"id": 1, "name": "   "}], "competitions": []},
            id="team-name-spaces",
        ),
        pytest.param(
            {"teams": [], "competitions": ["pl"]},
            id="competition-code-lowercase",
        ),
        pytest.param(
            {"teams": [], "competitions": ["A"]},
            id="competition-code-too-short",
        ),
        pytest.param(
            {"teams": [], "competitions": ["ABCDE"]},
            id="competition-code-too-long",
        ),
        pytest.param(
            {"teams": [], "competitions": ["A!B"]},
            id="competition-code-forbidden-char",
        ),
        pytest.param(
            {"teams": [], "competitions": [123]},
            id="competition-code-not-string",
        ),
    ],
)
def test_put_favorites_invalid_fields_return_422(client, bad_payload):
    registered = _register_ok(client, email="validate@example.com")
    headers = _bearer(registered["access_token"])

    # Favoris de référence déjà enregistrés
    client.put(
        "/api/favorites",
        headers=headers,
        json={"teams": [{"id": 9, "name": "Reference"}], "competitions": ["PL"]},
    )

    response = client.put("/api/favorites", headers=headers, json=bad_payload)
    _expect_validation(response)

    # Les favoris déjà enregistrés ne changent pas après un PUT refusé
    get_response = client.get("/api/favorites", headers=headers)
    assert get_response.status_code == 200, get_response.text
    assert get_response.json() == {
        "favorites": {
            "teams": [{"id": 9, "name": "Reference"}],
            "competitions": ["PL"],
        }
    }


def test_put_favorites_invalid_json_body_returns_422(client):
    registered = _register_ok(client, email="jsonbad@example.com")
    headers = _bearer(registered["access_token"])
    response = client.put(
        "/api/favorites",
        headers=headers,
        content="not-json",
    )
    _expect_validation(response)


# ---------------------------------------------------------------------------
# 8. Isolation entre utilisateurs
# ---------------------------------------------------------------------------


def test_favorites_isolated_between_users(client):
    a = _register_ok(client, email="userA@example.com", display_name="User A")
    b = _register_ok(client, email="userB@example.com", display_name="User B")
    headers_a = _bearer(a["access_token"])
    headers_b = _bearer(b["access_token"])

    client.put(
        "/api/favorites",
        headers=headers_a,
        json={
            "teams": [{"id": 1, "name": "Team A"}],
            "competitions": ["PL"],
        },
    )
    client.put(
        "/api/favorites",
        headers=headers_b,
        json={
            "teams": [{"id": 2, "name": "Team B"}],
            "competitions": ["DED"],
        },
    )

    response_a = client.get("/api/favorites", headers=headers_a)
    assert response_a.status_code == 200, response_a.text
    assert response_a.json() == {
        "favorites": {
            "teams": [{"id": 1, "name": "Team A"}],
            "competitions": ["PL"],
        }
    }

    response_b = client.get("/api/favorites", headers=headers_b)
    assert response_b.status_code == 200, response_b.text
    assert response_b.json() == {
        "favorites": {
            "teams": [{"id": 2, "name": "Team B"}],
            "competitions": ["DED"],
        }
    }


# ---------------------------------------------------------------------------
# 9. Persistance après nouvelle connexion (login)
# ---------------------------------------------------------------------------


def test_favorites_persist_after_login(client):
    email = "persist@example.com"
    _register_ok(client, email=email)

    login_response = client.post(
        "/api/auth/login",
        json={"email": email, "password": VALID_PASSWORD},
    )
    assert login_response.status_code == 200, login_response.text
    token = login_response.json()["access_token"]
    headers = _bearer(token)

    client.put(
        "/api/favorites",
        headers=headers,
        json={
            "teams": [{"id": 10, "name": "Persist Team"}],
            "competitions": ["SA"],
        },
    )

    # Nouvelle connexion du même utilisateur
    login_response2 = client.post(
        "/api/auth/login",
        json={"email": email, "password": VALID_PASSWORD},
    )
    assert login_response2.status_code == 200, login_response2.text
    token2 = login_response2.json()["access_token"]
    headers_after = _bearer(token2)

    response = client.get("/api/favorites", headers=headers_after)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "favorites": {
            "teams": [{"id": 10, "name": "Persist Team"}],
            "competitions": ["SA"],
        }
    }


# ---------------------------------------------------------------------------
# 10. Sécurité : XSS stocké tel quel, pas de mot de passe/hash dans les réponses
# ---------------------------------------------------------------------------


def test_favorites_store_script_and_quotes_as_is(client):
    registered = _register_ok(client, email="security@example.com")
    headers = _bearer(registered["access_token"])
    password = VALID_PASSWORD

    client.put(
        "/api/favorites",
        headers=headers,
        json={
            "teams": [{"id": 1, "name": '<script>alert("xss</script>")</script>'}],
            "competitions": ["PL"],
        },
    )

    response = client.get("/api/favorites", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    team = body["favorites"]["teams"][0]
    assert team["name"] == '<script>alert("xss</script>")</script>'

    # Le mot de passe et le hash n'apparaissent dans aucune réponse
    assert password not in response.text
    assert "password_hash" not in response.text


# ---------------------------------------------------------------------------
# 11. CORS preflight pour /api/favorites
# ---------------------------------------------------------------------------


def test_cors_preflight_favorites_put(client):
    response = client.options(
        "/api/favorites",
        headers={
            "Origin": PROD_ORIGIN,
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert response.status_code in {200, 204}, response.text
    assert response.headers.get("access-control-allow-origin") == PROD_ORIGIN
    allow_methods = response.headers.get("access-control-allow-methods", "")
    assert "PUT" in allow_methods, allow_methods


# ---------------------------------------------------------------------------
# 12. Non-régression : GET /api/competitions -> 200 et 7 compétitions (plan gratuit)
# ---------------------------------------------------------------------------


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
