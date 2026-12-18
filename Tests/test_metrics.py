"""Tests de la route GET /metrics (jeton X-Metrics-Token), sans réseau.

Réutilise la méthode de configuration de Tests/test_favorites.py :
variables d'environnement avant l'import de main, SQLite temporaire dans
tmp_path, TestClient dans un « with ». Chaque test fixe lui-même
METRICS_TOKEN via monkeypatch, sans dépendre de l'ordre d'exécution.
"""

from __future__ import annotations

import logging
import os
import sys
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

from fastapi.testclient import TestClient  # noqa: E402

import auth  # noqa: E402
import db  # noqa: E402
import main  # noqa: E402

HEADER = "X-Metrics-Token"
METRICS_TOKEN = "metrics-test-token-0123456789abcdef"
EXPECTED_COUNTERS = {
    "cache_hits",
    "cache_misses",
    "upstream_success",
    "stale_fallbacks",
}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    database_path = tmp_path / "pitchside_metrics_test.db"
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


def _expect_not_found(response) -> None:
    assert response.status_code == 404, response.text
    assert response.json() == {"detail": "Not Found"}


# ---------------------------------------------------------------------------
# 1. METRICS_TOKEN absente ou vide : /metrics répond 404, avec ou sans en-tête
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "token_env",
    [None, "", "   "],
    ids=["absent", "empty", "whitespace"],
)
def test_metrics_unavailable_without_token_config(client, monkeypatch, token_env):
    if token_env is None:
        monkeypatch.delenv("METRICS_TOKEN", raising=False)
    else:
        monkeypatch.setenv("METRICS_TOKEN", token_env)

    for headers in ({}, {HEADER: ""}, {HEADER: METRICS_TOKEN}, {HEADER: token_env or ""}):
        response = client.get("/metrics", headers=headers)
        _expect_not_found(response)


# ---------------------------------------------------------------------------
# 2. METRICS_TOKEN définie + bon en-tête : 200 avec les compteurs
# ---------------------------------------------------------------------------


def test_metrics_with_valid_token_returns_counters(client, monkeypatch):
    monkeypatch.setenv("METRICS_TOKEN", METRICS_TOKEN)
    response = client.get("/metrics", headers={HEADER: METRICS_TOKEN})
    assert response.status_code == 200, response.text
    body = response.json()
    assert isinstance(body, dict)
    missing = EXPECTED_COUNTERS - set(body)
    assert not missing, f"compteurs manquants : {missing}"
    for name in EXPECTED_COUNTERS:
        assert isinstance(body[name], int) and body[name] >= 0, (name, body[name])
    assert "started_at" in body and isinstance(body["started_at"], str)
    assert "cache_entries" in body and isinstance(body["cache_entries"], int)
    assert "uptime_seconds" in body
    assert body["uptime_seconds"] is None or body["uptime_seconds"] >= 0


# ---------------------------------------------------------------------------
# 3. En-tête absent, vide, différent d'un caractère ou autre casse : 404
# ---------------------------------------------------------------------------


def test_metrics_header_mismatch_cases_return_404(client, monkeypatch):
    monkeypatch.setenv("METRICS_TOKEN", METRICS_TOKEN)
    replacement = "A" if METRICS_TOKEN[-1] != "A" else "B"
    one_char_off = METRICS_TOKEN[:-1] + replacement
    assert one_char_off != METRICS_TOKEN

    cases = {
        "absent": {},
        "empty": {HEADER: ""},
        "one-char-different": {HEADER: one_char_off},
        "one-char-appended": {HEADER: METRICS_TOKEN + "x"},
        "one-char-truncated": {HEADER: METRICS_TOKEN[:-1]},
        "uppercase": {HEADER: METRICS_TOKEN.upper()},
        "swapped-case": {HEADER: METRICS_TOKEN.swapcase()},
    }
    for name, headers in cases.items():
        response = client.get("/metrics", headers=headers)
        assert response.status_code == 404, f"{name}: {response.text}"
        assert response.json() == {"detail": "Not Found"}, name


# ---------------------------------------------------------------------------
# 4. La 404 de /metrics est identique à celle d'une route inexistante
# ---------------------------------------------------------------------------


def test_metrics_404_matches_unknown_route(client, monkeypatch):
    monkeypatch.setenv("METRICS_TOKEN", METRICS_TOKEN)

    metrics_response = client.get("/metrics", headers={HEADER: "wrong-" + METRICS_TOKEN})
    unknown_response = client.get("/route-inexistante-pitchside")

    assert metrics_response.status_code == 404, metrics_response.text
    assert unknown_response.status_code == 404, unknown_response.text
    assert metrics_response.status_code == unknown_response.status_code
    assert metrics_response.json() == unknown_response.json()
    assert metrics_response.content == unknown_response.content


# ---------------------------------------------------------------------------
# 5. Le jeton n'apparaît ni dans les réponses ni dans les journaux
# ---------------------------------------------------------------------------


def test_metrics_token_not_leaked_in_responses_or_logs(client, monkeypatch, caplog):
    monkeypatch.setenv("METRICS_TOKEN", METRICS_TOKEN)

    with caplog.at_level(logging.DEBUG, logger="pitchside"):
        ok_response = client.get("/metrics", headers={HEADER: METRICS_TOKEN})
        denied_response = client.get("/metrics", headers={HEADER: "x" * len(METRICS_TOKEN)})
        missing_response = client.get("/metrics")
        health_response = client.get("/health")

    assert ok_response.status_code == 200, ok_response.text
    assert denied_response.status_code == 404, denied_response.text
    assert missing_response.status_code == 404, missing_response.text
    assert health_response.status_code == 200, health_response.text

    for label, response in {
        "ok": ok_response,
        "denied": denied_response,
        "missing": missing_response,
        "health": health_response,
    }.items():
        assert METRICS_TOKEN not in response.text, label
        for header_name, header_value in response.headers.items():
            assert METRICS_TOKEN not in header_value, (label, header_name)

    assert METRICS_TOKEN not in caplog.text
    for record in caplog.records:
        assert METRICS_TOKEN not in record.getMessage()
        assert METRICS_TOKEN not in (record.exc_text or "")


# ---------------------------------------------------------------------------
# 6. /health reste public et répond 200 sans en-tête
# ---------------------------------------------------------------------------


def test_health_is_public_without_header(client, monkeypatch):
    monkeypatch.setenv("METRICS_TOKEN", METRICS_TOKEN)
    response = client.get("/health")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    assert body["provider"] == "football-data.org"
    assert isinstance(body["cache_entries"], int)
