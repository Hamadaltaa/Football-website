"""Tests de non-régression de la robustesse du fournisseur football-data.org.

Aucun appel réseau : toutes les réponses HTTP sont simulées via
httpx.MockTransport. Ces tests protègent deux corrections appliquées dans
provider/football_data.py :

  1. ``get_matches`` ignore un match dont ``utcDate`` est absent, null, non
     textuel, vide ou uniquement composé d'espaces, sans lever d'exception.
     Les matchs valides restent retournés et triés chronologiquement ; aucun
     ``ProviderMatch`` avec ``utc_date`` non-str ou vide n'est produit.
  2. ``get_standings`` ignore une ligne de tableau TOTAL dont ``position`` est
     absent/null/non entier/booléen, ou dont ``team``/``team.name`` est
     absent/vide/non textuel, sans lever d'exception. Les lignes valides sont
     conservées avec un ``team_name`` strippé et une ``position`` entière.
"""

from __future__ import annotations

import os
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Valeur factice, jamais une vraie clé API.
os.environ.setdefault("FOOTBALL_DATA_API_KEY", "test-key")

import httpx  # noqa: E402
from provider.base import ProviderMatch, ProviderStandingRow  # noqa: E402
from provider.football_data import FootballDataProvider  # noqa: E402


BASE_URL = "https://api.football-data.org/v4"
TEST_API_KEY = "test-key"

_MISSING = object()


def _make_provider(payload: Any):
    """Fournisseur branché sur un transport HTTP simulé (aucun réseau)."""
    captured: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        captured.append(str(request.url))
        return httpx.Response(200, json=payload)

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport)
    provider = FootballDataProvider(
        client=client,
        base_url=BASE_URL,
        api_key=TEST_API_KEY,
        min_interval=0.0,
    )
    return provider, captured


def _raw_match(
    fixture_id: int,
    utc_date: Any = _MISSING,
    *,
    competition_id: int = 2021,
) -> dict[str, Any]:
    """Match brut /matches. `_MISSING` retire complètement la clé utcDate."""
    match: dict[str, Any] = {
        "id": fixture_id,
        "status": "SCHEDULED",
        "matchday": 10,
        "homeTeam": {"id": 1, "name": "Équipe Test"},
        "awayTeam": {"id": 2, "name": "Équipe Adversaire"},
        "competition": {
            "id": competition_id,
            "code": "PL",
            "name": "Premier League",
        },
        "score": {"fullTime": {"home": None, "away": None}},
    }
    if utc_date is not _MISSING:
        match["utcDate"] = utc_date
    return match


def _valid_row(
    *,
    position: int = 1,
    team_name: str = "Équipe Test",
    team_id: int = 1,
) -> dict[str, Any]:
    """Ligne de classement TOTAL valide."""
    return {
        "position": position,
        "team": {"id": team_id, "name": team_name},
        "playedGames": 10,
        "won": 6,
        "draw": 2,
        "lost": 2,
        "goalsFor": 15,
        "goalsAgainst": 8,
        "goalDifference": 7,
        "points": 20,
        "form": "WWDLW",
    }


def _row_with(**overrides: Any) -> dict[str, Any]:
    """Copie une ligne valide en remplaçant/supprimant les clés demandées."""
    row = _valid_row(position=99, team_name="Ligne Invalide", team_id=99)
    for key, value in overrides.items():
        if value is _MISSING:
            row.pop(key, None)
        else:
            row[key] = value
    return row


def _standings_payload(rows: list[Any]) -> dict[str, Any]:
    return {
        "competition": {"id": 2021, "code": "PL", "name": "Premier League"},
        "standings": [
            {
                "type": "TOTAL",
                "stage": "REGULAR_SEASON",
                "table": rows,
            }
        ],
    }


def _assert_matches_contract(matches: list[ProviderMatch]) -> None:
    for match in matches:
        assert isinstance(match, ProviderMatch)
        assert isinstance(match.utc_date, str)
        assert match.utc_date.strip() != ""
        assert match.utc_date == match.utc_date.strip()


def _assert_standings_rows_contract(rows: list[ProviderStandingRow]) -> None:
    for row in rows:
        assert isinstance(row, ProviderStandingRow)
        assert isinstance(row.position, int)
        assert not isinstance(row.position, bool)
        assert isinstance(row.team_name, str)
        assert row.team_name.strip() != ""
        assert row.team_name == row.team_name.strip()


# ---------------------------------------------------------------------------
# 1. get_matches : utcDate invalide -> match ignoré, tri préservé
# ---------------------------------------------------------------------------

INVALID_UTC_DATES = [
    pytest.param(_MISSING, id="absent"),
    pytest.param(None, id="null"),
    pytest.param("", id="chaine-vide"),
    pytest.param("   ", id="espaces-uniquement"),
    pytest.param("\t\n ", id="espaces-divers"),
    pytest.param(123, id="entier"),
    pytest.param(0, id="zero"),
    pytest.param(1.5, id="flottant"),
    pytest.param(True, id="booleen"),
    pytest.param(["2026-12-18T20:00:00Z"], id="liste"),
    pytest.param({"date": "2026-12-18T20:00:00Z"}, id="objet"),
]


@pytest.mark.parametrize("bad_utc_date", INVALID_UTC_DATES)
async def test_get_matches_ignore_utc_date_invalide_et_trie_les_valides(
    bad_utc_date,
):
    payload = {
        "matches": [
            _raw_match(101, "2026-12-18T20:00:00Z"),
            _raw_match(202, bad_utc_date),
            _raw_match(303, "2026-12-17T15:00:00Z"),
        ]
    }
    provider, captured = _make_provider(payload)

    matches = await provider.get_matches(
        ["PL"], date(2026, 12, 17), date(2026, 12, 19)
    )

    assert len(captured) == 1
    # Le match invalide est écarté, les deux matchs valides restent triés.
    assert [match.provider_id for match in matches] == ["303", "101"]
    assert [match.utc_date for match in matches] == [
        "2026-12-17T15:00:00Z",
        "2026-12-18T20:00:00Z",
    ]
    _assert_matches_contract(matches)


async def test_get_matches_uniquement_dates_invalides_retourne_liste_vide():
    payload = {
        "matches": [
            _raw_match(1, None),
            _raw_match(2, "   "),
            _raw_match(3, _MISSING),
        ]
    }
    provider, _ = _make_provider(payload)

    matches = await provider.get_matches(
        ["PL"], date(2026, 12, 17), date(2026, 12, 19)
    )

    assert matches == []


async def test_get_matches_date_utc_valide_conservee_et_ordre_chronologique():
    payload = {
        "matches": [
            _raw_match(1, "2026-12-19T12:00:00Z"),
            _raw_match(2, None),  # match invalide intercalé : n'affecte pas le tri
            _raw_match(3, "2026-12-17T08:30:00Z"),
            _raw_match(4, ""),
            _raw_match(5, "2026-12-18T20:00:00Z"),
        ]
    }
    provider, _ = _make_provider(payload)

    matches = await provider.get_matches(
        ["PL"], date(2026, 12, 17), date(2026, 12, 19)
    )

    assert [match.provider_id for match in matches] == ["3", "5", "1"]
    assert [match.utc_date for match in matches] == [
        "2026-12-17T08:30:00Z",
        "2026-12-18T20:00:00Z",
        "2026-12-19T12:00:00Z",
    ]
    _assert_matches_contract(matches)


# ---------------------------------------------------------------------------
# 2. get_standings : position ou équipe invalide -> ligne ignorée
# ---------------------------------------------------------------------------

INVALID_POSITIONS = [
    pytest.param(_MISSING, id="position-absente"),
    pytest.param(None, id="position-null"),
    pytest.param("1", id="position-chaine"),
    pytest.param("", id="position-chaine-vide"),
    pytest.param("   ", id="position-espaces"),
    pytest.param(1.0, id="position-flottant"),
    pytest.param(1.5, id="position-flottant-non-entier"),
    pytest.param(True, id="position-booleen-vrai"),
    pytest.param(False, id="position-booleen-faux"),
    pytest.param([1], id="position-liste"),
    pytest.param({"value": 1}, id="position-objet"),
]


@pytest.mark.parametrize("bad_position", INVALID_POSITIONS)
async def test_get_standings_ignore_ligne_position_invalide(bad_position):
    good_before = _valid_row(position=1, team_name="Équipe Test", team_id=1)
    bad_row = _row_with(position=bad_position)
    good_after = _valid_row(position=2, team_name="Autre Équipe", team_id=2)
    provider, _ = _make_provider(
        _standings_payload([good_before, bad_row, good_after])
    )

    standings = await provider.get_standings("PL", 2026)

    assert [row.team_name for row in standings.rows] == [
        "Équipe Test",
        "Autre Équipe",
    ]
    assert [row.position for row in standings.rows] == [1, 2]
    _assert_standings_rows_contract(standings.rows)


INVALID_TEAMS = [
    pytest.param(_MISSING, id="team-absent"),
    pytest.param(None, id="team-null"),
    pytest.param({}, id="team-objet-vide"),
    pytest.param([], id="team-liste-vide"),
    pytest.param("Équipe Test", id="team-chaine"),
    pytest.param(123, id="team-entier"),
    pytest.param({"id": 1}, id="team-name-absent"),
    pytest.param({"id": 1, "name": None}, id="team-name-null"),
    pytest.param({"id": 1, "name": 123}, id="team-name-entier"),
    pytest.param({"id": 1, "name": True}, id="team-name-booleen"),
    pytest.param({"id": 1, "name": ["Équipe Test"]}, id="team-name-liste"),
    pytest.param({"id": 1, "name": {}}, id="team-name-objet"),
    pytest.param({"id": 1, "name": ""}, id="team-name-vide"),
    pytest.param({"id": 1, "name": "   "}, id="team-name-espaces"),
    pytest.param({"id": 1, "name": "\t\n"}, id="team-name-espaces-divers"),
]


@pytest.mark.parametrize("bad_team", INVALID_TEAMS)
async def test_get_standings_ignore_ligne_equipe_ou_nom_invalide(bad_team):
    good_before = _valid_row(position=1, team_name="Équipe Test", team_id=1)
    bad_row = _row_with(team=bad_team)
    good_after = _valid_row(position=2, team_name="Autre Équipe", team_id=2)
    provider, _ = _make_provider(
        _standings_payload([good_before, bad_row, good_after])
    )

    standings = await provider.get_standings("PL", 2026)

    assert [row.team_name for row in standings.rows] == [
        "Équipe Test",
        "Autre Équipe",
    ]
    assert [row.position for row in standings.rows] == [1, 2]
    _assert_standings_rows_contract(standings.rows)


async def test_get_standings_ligne_valide_nom_strippe_et_position_entier():
    row = _valid_row(position=7, team_name="  Équipe Test  ", team_id=42)
    provider, _ = _make_provider(_standings_payload([row]))

    standings = await provider.get_standings("PL", 2026)

    assert standings.competition_code == "PL"
    assert standings.season == 2026
    assert len(standings.rows) == 1
    parsed = standings.rows[0]
    assert parsed.position == 7
    assert isinstance(parsed.position, int) and not isinstance(parsed.position, bool)
    assert parsed.team_name == "Équipe Test"
    assert parsed.team_id == 42
    assert parsed.played == 10
    assert parsed.points == 20
    _assert_standings_rows_contract(standings.rows)


async def test_get_standings_aucune_ligne_valide_retourne_rows_vide():
    bad_rows = [
        _row_with(position=None),
        _row_with(position="1"),
        _row_with(team=None),
        _row_with(team={"id": 1, "name": "   "}),
        "pas-un-objet",
    ]
    provider, _ = _make_provider(_standings_payload(bad_rows))

    standings = await provider.get_standings("PL", 2026)

    assert standings.rows == []
    assert standings.competition_code == "PL"
    assert standings.season == 2026
