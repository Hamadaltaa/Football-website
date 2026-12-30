"""Tests des en-têtes de sécurité, du cache, de la limite de corps et des docs.

Même schéma d'isolation que Tests/test_auth.py : variables d'environnement
positionnées avant l'import de main, base SQLite temporaire dans tmp_path via
le moteur SQLAlchemy remplacé avant chaque TestClient, aucun accès réseau et
aucune écriture dans dev.db.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TEST_JWT_SECRET = "pitchside-test-secret-0123456789abcdefghijklmnopqrstuvwxyz"
PROD_ORIGIN = "https://hamadaltaa.github.io"

# Configuration obligatoire AVANT l'import de main (main lit APP_ENV,
# CORS_ORIGINS, etc. au chargement du module).
os.environ["APP_ENV"] = "test"
os.environ["JWT_SECRET"] = TEST_JWT_SECRET
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["CORS_ORIGINS"] = (
    f"{PROD_ORIGIN},http://localhost:5500,http://127.0.0.1:5500"
)

from fastapi.testclient import TestClient  # noqa: E402

import auth  # noqa: E402
import db  # noqa: E402
import main  # noqa: E402

MAX_BODY_BYTES = 65536


@pytest.fixture()
def client(tmp_path, monkeypatch):
    database_path = tmp_path / "pitchside_security_headers_test.db"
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


def _assert_security_headers(response) -> None:
    assert response.headers.get("x-content-type-options") == "nosniff"
    assert response.headers.get("referrer-policy") == "no-referrer"
    assert response.headers.get("x-frame-options") == "DENY"


def _chunks(total: int, chunk_size: int = 8192):
    remaining = total
    while remaining > 0:
        size = min(chunk_size, remaining)
        yield b"x" * size
        remaining -= size


# ---------------------------------------------------------------------------
# 1. En-têtes de sécurité sur 200, 404 et préflight CORS
# ---------------------------------------------------------------------------


def test_security_headers_on_health_200(client):
    response = client.get("/health")

    assert response.status_code == 200, response.text
    _assert_security_headers(response)


def test_security_headers_on_unknown_route_404(client):
    response = client.get("/route-qui-nexiste-pas")

    assert response.status_code == 404, response.text
    _assert_security_headers(response)


def test_security_headers_on_cors_preflight(client):
    response = client.options(
        "/api/auth/login",
        headers={
            "Origin": PROD_ORIGIN,
            "Access-Control-Request-Method": "POST",
        },
    )

    assert response.status_code in {200, 204}, response.text
    assert response.headers.get("access-control-allow-origin") == PROD_ORIGIN
    _assert_security_headers(response)


# ---------------------------------------------------------------------------
# 2. Cache-Control: no-store sur /api/auth/* et /api/favorites, absent /health
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path", "expected_statuses"),
    [
        pytest.param("GET", "/api/auth/me", {401}, id="auth-me-401"),
        pytest.param("GET", "/api/auth/inconnu", {404}, id="auth-inconnu-404"),
        pytest.param("GET", "/api/favorites", {401}, id="favorites-401"),
        pytest.param(
            "GET", "/api/favorites/sous-chemin", {404}, id="favorites-sous-chemin-404"
        ),
    ],
)
def test_cache_control_no_store_on_sensitive_paths_including_errors(
    client, method, path, expected_statuses
):
    response = client.request(method, path)

    assert response.status_code in expected_statuses, response.text
    assert response.headers.get("cache-control") == "no-store"
    _assert_security_headers(response)


def test_cache_control_no_store_on_auth_validation_error(client):
    response = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "WrongPassword!1"},
    )

    assert response.status_code == 401, response.text
    assert response.headers.get("cache-control") == "no-store"


def test_cache_control_absent_on_health(client):
    response = client.get("/health")

    assert response.status_code == 200, response.text
    assert "cache-control" not in response.headers


# ---------------------------------------------------------------------------
# 3. HSTS et CSP en production, absents en development
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/health", "/route-qui-nexiste-pas"])
def test_hsts_and_csp_present_in_production(client, monkeypatch, path):
    monkeypatch.setattr(main, "APP_ENV", "production")

    response = client.get(path)

    assert response.status_code in {200, 404}, response.text
    assert response.headers.get("strict-transport-security") == "max-age=31536000"
    assert (
        response.headers.get("content-security-policy")
        == "default-src 'none'; frame-ancestors 'none'"
    )
    _assert_security_headers(response)


@pytest.mark.parametrize("path", ["/health", "/route-qui-nexiste-pas"])
def test_hsts_and_csp_absent_in_development(client, monkeypatch, path):
    monkeypatch.setattr(main, "APP_ENV", "development")

    response = client.get(path)

    assert response.status_code in {200, 404}, response.text
    assert "strict-transport-security" not in response.headers
    assert "content-security-policy" not in response.headers
    _assert_security_headers(response)


# ---------------------------------------------------------------------------
# 4. 413 PAYLOAD_TOO_LARGE avec et sans Content-Length, CORS conservé
# ---------------------------------------------------------------------------


def _assert_payload_too_large(response) -> None:
    assert response.status_code == 413, response.text
    body = response.json()
    assert set(body) == {"detail"}
    detail = body["detail"]
    assert isinstance(detail, dict)
    assert set(detail) == {"code", "message"}
    assert detail["code"] == "PAYLOAD_TOO_LARGE"
    assert isinstance(detail["message"], str) and detail["message"]
    _assert_security_headers(response)


def test_payload_too_large_with_content_length_keeps_cors(client):
    response = client.post(
        "/api/auth/register",
        headers={"Origin": PROD_ORIGIN, "Content-Type": "application/json"},
        content=b"x" * (MAX_BODY_BYTES + 1),
    )

    _assert_payload_too_large(response)
    assert response.headers.get("access-control-allow-origin") == PROD_ORIGIN


def test_payload_too_large_without_content_length_streaming_keeps_cors(client):
    # Un itérateur ne fournit pas de Content-Length : le corps est envoyé en
    # plusieurs morceaux (streaming/chunked) et dépasse la limite en cumulé.
    response = client.post(
        "/api/auth/register",
        headers={"Origin": PROD_ORIGIN, "Content-Type": "application/json"},
        content=_chunks(MAX_BODY_BYTES + 1),
    )

    _assert_payload_too_large(response)
    assert response.headers.get("access-control-allow-origin") == PROD_ORIGIN


def test_payload_too_large_with_content_length_keeps_cors_on_favorites(client):
    response = client.put(
        "/api/favorites",
        headers={"Origin": PROD_ORIGIN, "Content-Type": "application/json"},
        content=b"x" * (MAX_BODY_BYTES + 1),
    )

    _assert_payload_too_large(response)
    assert response.headers.get("access-control-allow-origin") == PROD_ORIGIN


# ---------------------------------------------------------------------------
# 5. Corps de 64 Kio exactement non refusé
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["content-length", "chunked"])
def test_exact_max_body_size_is_not_rejected(client, mode):
    if mode == "content-length":
        body: bytes | object = b"x" * MAX_BODY_BYTES
    else:
        body = _chunks(MAX_BODY_BYTES)

    response = client.post(
        "/api/auth/register",
        headers={"Content-Type": "application/json"},
        content=body,
    )

    assert response.status_code != 413, response.text
    if response.headers.get("content-type", "").startswith("application/json"):
        payload = response.json()
        if isinstance(payload, dict) and isinstance(payload.get("detail"), dict):
            assert payload["detail"].get("code") != "PAYLOAD_TOO_LARGE"


# ---------------------------------------------------------------------------
# 6. /docs, /redoc et /openapi.json en 404 en production (sous-processus)
# ---------------------------------------------------------------------------


def test_docs_and_openapi_are_404_in_production_subprocess():
    script = (
        "import json\n"
        "import main\n"
        "from fastapi.testclient import TestClient\n"
        "client = TestClient(main.app)\n"
        "paths = ['/docs', '/redoc', '/openapi.json']\n"
        "result = {\n"
        "    'app_env': main.APP_ENV,\n"
        "    'docs_url': main.app.docs_url,\n"
        "    'openapi_url': main.app.openapi_url,\n"
        "    'statuses': {path: client.get(path).status_code for path in paths},\n"
        "}\n"
        "print(json.dumps(result))\n"
    )
    env = os.environ.copy()
    env.update(
        {
            "APP_ENV": "production",
            "JWT_SECRET": TEST_JWT_SECRET,
            "DATABASE_URL": "sqlite:///:memory:",
            "CORS_ORIGINS": PROD_ORIGIN,
            "PYTHONPATH": str(ROOT),
        }
    )

    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert completed.returncode == 0, (
        f"stdout={completed.stdout!r}\nstderr={completed.stderr!r}"
    )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    assert lines, completed.stdout
    data = json.loads(lines[-1])
    assert data["app_env"] == "production"
    assert data["docs_url"] is None
    assert data["openapi_url"] is None
    assert data["statuses"] == {
        "/docs": 404,
        "/redoc": 404,
        "/openapi.json": 404,
    }
