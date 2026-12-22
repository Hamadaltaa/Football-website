"""Tests du fournisseur football-data.org (contrat provider/).

Aucun appel réseau : tous les appels HTTP passent par httpx.MockTransport.
Données neutres uniquement ("Test FC", "Joueur Test"). Aucune vraie clé API.
Les tests sont écrits contre l'implémentation réelle de provider/ :
  * exceptions et DTOs définis dans provider.base (ProviderPlayer / ProviderClub)
  * FootballDataProvider.get_competition_clubs est async
  * le client HTTP est un httpx.AsyncClient (transport MockTransport)
"""

from __future__ import annotations

import logging
import os
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Valeur factice, jamais une vraie clé API. Injecte explicitement dans le
# constructeur de FootballDataProvider dans la fabrique de test.
os.environ.setdefault("FOOTBALL_DATA_API_KEY", "test-key")

import httpx  # noqa: E402
from provider.base import (  # noqa: E402
    ProviderAccessDenied,
    ProviderBadResponse,
    ProviderClub,
    ProviderError,
    ProviderPlayer,
    ProviderRateLimited,
    ProviderUnavailable,
)
from provider.football_data import FootballDataProvider  # noqa: E402
from provider.registry import get_clubs_provider, register_provider  # noqa: E402


BASE_URL = "https://api.football-data.org/v4"
TEST_API_KEY = "test-key"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class _Handler:
    """Stub de transport async capturant les appels et renvoyant des réponses."""

    def __init__(self, sequence):
        self.sequence = list(sequence)
        self.paths = []
        self.count = 0

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.count += 1
        self.paths.append(str(request.url))
        if not self.sequence:
            raise AssertionError(
                f"appel HTTP inattendu n°{self.count} vers {request.url}"
            )
        item = self.sequence.pop(0)
        if isinstance(item, BaseException):
            raise item
        status, payload, headers = item
        kwargs = {"headers": headers or {}}
        if isinstance(payload, dict):
            kwargs["json"] = payload
        else:
            kwargs["content"] = payload if isinstance(payload, bytes) else str(payload).encode()
        return httpx.Response(status, **kwargs)


def _full_team_payload(
    club_id=1,
    club_name="Test FC",
    country="France",
    stadium="Stade Test",
    coach_name="Entraîneur Test",
    players=None,
):
    if players is None:
        players = [
            {
                "id": 101,
                "name": "Joueur Test 1",
                "position": "Attaquant",
                "dateOfBirth": "1990-01-01",
                "nationality": "France",
            },
            {
                "id": 102,
                "name": "Joueur Test 2",
                "position": "Milieu",
                "dateOfBirth": "1991-02-02",
                "nationality": "Espagne",
            },
            {
                "id": 103,
                "name": "Joueur Test 3",
                "position": "Défenseur",
                "dateOfBirth": "1992-03-03",
                "nationality": "Allemagne",
            },
        ]
    return {
        "teams": [
            {
                "id": club_id,
                "name": club_name,
                "shortName": "TFC",
                "tla": "TFC",
                "clubColors": "Blue / White",
                "area": {"name": country},
                "venue": stadium,
                "founded": 1990,
                "address": "1 Rue Test",
                "website": "https://testfc.example.com",
                "coach": {"name": coach_name, "nationality": "France"},
                "crest": "https://testfc.example.com/crest.png",
                "squad": players,
            }
        ]
    }


def _make_provider(
    handler,
    *,
    min_interval=0.0,
    max_retries=2,
    api_key=TEST_API_KEY,
    base_url=BASE_URL,
    sleep=None,
):
    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport)
    return (
        FootballDataProvider(
            client=client,
            base_url=base_url,
            api_key=api_key,
            min_interval=min_interval,
            max_retries=max_retries,
            sleep=sleep,
        ),
        client,
    )


# ===========================================================================
# Partie 1 — suite de contrat (football-data est le seul fournisseur aujourd'hui)
# ===========================================================================


async def test_full_club_with_coach_and_three_players_is_complete():
    handler = _Handler([(200, _full_team_payload(), None)])
    provider, _ = _make_provider(handler)
    clubs = await provider.get_competition_clubs("FL1")
    assert handler.count == 1
    assert len(clubs) == 1
    club = clubs[0]
    assert isinstance(club, ProviderClub)
    assert club.provider_id == "1"
    assert isinstance(club.provider_id, str)
    assert club.name == "Test FC"
    assert club.country == "France"
    assert club.stadium == "Stade Test"
    assert club.coach == "Entraîneur Test"
    assert club.tla == "TFC"
    assert club.colors == "Blue / White"
    assert not hasattr(club, "crest_url")
    assert club.is_complete is True
    assert len(club.players) == 3
    p1 = club.players[0]
    assert isinstance(p1, ProviderPlayer)
    assert p1.provider_id == "101"
    assert isinstance(p1.provider_id, str)
    assert p1.name == "Joueur Test 1"
    assert p1.position == "Attaquant"
    assert p1.date_of_birth == date(1990, 1, 1)
    assert p1.nationality == "France"


async def test_club_without_coach_coach_none_and_incomplete():
    payload = _full_team_payload(coach_name=None)
    payload["teams"][0].pop("coach", None)
    handler = _Handler([(200, payload, None)])
    provider, _ = _make_provider(handler)
    clubs = await provider.get_competition_clubs("FL1")
    club = clubs[0]
    assert club.coach is None
    assert club.is_complete is False


@pytest.mark.parametrize("squad", [None, []])
async def test_club_with_empty_or_absent_squad(squad):
    payload = _full_team_payload(players=[])
    if squad is None:
        del payload["teams"][0]["squad"]
    else:
        payload["teams"][0]["squad"] = []
    handler = _Handler([(200, payload, None)])
    provider, _ = _make_provider(handler)
    club = (await provider.get_competition_clubs("FL1"))[0]
    assert club.players == ()
    assert club.is_complete is False


async def test_player_null_or_invalid_fields_kept_with_none():
    payload = _full_team_payload(
        players=[
            {
                "id": 101,
                "name": "Joueur Test 1",
                "position": None,
                "dateOfBirth": "not-a-date",
                "nationality": None,
            },
            {
                "id": 102,
                "name": "Joueur Test 2",
                "position": "Milieu",
                "dateOfBirth": "1991-02-02",
                "nationality": "Espagne",
            },
        ]
    )
    handler = _Handler([(200, payload, None)])
    provider, _ = _make_provider(handler)
    club = (await provider.get_competition_clubs("FL1"))[0]
    assert len(club.players) == 2
    p1, p2 = club.players
    assert p1.provider_id == "101"
    assert isinstance(p1.provider_id, str)
    assert p1.position is None
    assert p1.date_of_birth is None
    assert p1.nationality is None
    assert p2.provider_id == "102"
    assert isinstance(p2.provider_id, str)
    assert p2.position == "Milieu"
    assert p2.date_of_birth == date(1991, 2, 2)
    assert p2.nationality == "Espagne"


async def test_entries_without_id_or_name_ignored_without_exception():
    payload = {
        "teams": [
            {"id": 1, "name": "Test FC"},
            {"name": "Sans ID"},  # pas d'id -> ignoré
            {"id": 2},  # pas de nom -> ignoré
            {"id": 3, "name": ""},  # nom vide -> ignoré
            {"id": "abc", "name": "Mauvais ID"},  # id invalide -> ignoré
        ]
    }
    handler = _Handler([(200, payload, None)])
    provider, _ = _make_provider(handler)
    clubs = await provider.get_competition_clubs("FL1")
    assert len(clubs) == 1
    assert clubs[0].provider_id == "1"
    assert isinstance(clubs[0].provider_id, str)
    assert clubs[0].name == "Test FC"


async def test_duplicate_provider_id_kept_once_first():
    payload = {
        "teams": [
            {"id": 1, "name": "Test FC", "area": {"name": "France"}},
            {"id": 1, "name": "Doublon", "area": {"name": "France"}},
            {"id": 2, "name": "Autre FC", "area": {"name": "France"}},
        ]
    }
    handler = _Handler([(200, payload, None)])
    provider, _ = _make_provider(handler)
    clubs = await provider.get_competition_clubs("FL1")
    assert [c.provider_id for c in clubs] == ["1", "2"]
    assert all(isinstance(c.provider_id, str) for c in clubs)
    assert clubs[0].name == "Test FC"


async def test_empty_strings_become_none_and_long_strings_truncated():
    payload = {
        "teams": [
            {
                "id": 1,
                "name": "A" * 200,  # tronqué à 120
                "area": {"name": "B" * 150},  # pays tronqué à 80
                "venue": "C" * 200,  # stade tronqué à 120
                "coach": {"name": "D" * 200, "nationality": ""},  # coach 120, nationalité vide
                "tla": "H" * 30,  # tronqué à 10
                "clubColors": "I" * 150,  # tronqué à 100
                "squad": [
                    {
                        "id": 101,
                        "name": "E" * 200,  # 120
                        "position": "F" * 50,  # 20
                        "dateOfBirth": "1990-01-01",
                        "nationality": "G" * 150,  # 80
                    },
                    {"id": 102, "name": "  ", "position": "Milieu", "dateOfBirth": "1991-02-02", "nationality": "Espagne"},  # nom vide -> ignoré
                ],
            }
        ]
    }
    handler = _Handler([(200, payload, None)])
    provider, _ = _make_provider(handler)
    club = (await provider.get_competition_clubs("FL1"))[0]
    assert club.name == "A" * 120
    assert club.country == "B" * 80
    assert club.stadium == "C" * 120
    assert club.coach == "D" * 120
    assert club.tla == "H" * 10
    assert club.colors == "I" * 100
    assert len(club.players) == 1
    p = club.players[0]
    assert p.name == "E" * 120
    assert p.position == "F" * 20
    assert p.nationality == "G" * 80


async def test_403_provider_access_denied_single_request():
    handler = _Handler([(403, None, None)])
    provider, _ = _make_provider(handler)
    with pytest.raises(ProviderAccessDenied):
        await provider.get_competition_clubs("FL1")
    assert handler.count == 1


async def test_429_retries_then_rate_limited_retry_after_respected():
    sleeps = []

    async def fake_sleep(delay):
        sleeps.append(delay)

    headers = {"Retry-After": "10"}
    handler = _Handler(
        [(429, None, headers), (429, None, headers), (429, None, headers)]
    )
    provider, _ = _make_provider(handler, max_retries=2, sleep=fake_sleep)
    with pytest.raises(ProviderRateLimited) as exc:
        await provider.get_competition_clubs("FL1")
    assert handler.count == 3
    assert exc.value.retry_after == 10.0
    assert sleeps == [10.0, 10.0]


async def test_429_retry_after_capped_at_60():
    sleeps = []

    async def fake_sleep(delay):
        sleeps.append(delay)

    headers = {"Retry-After": "999"}
    handler = _Handler(
        [(429, None, headers), (429, None, headers), (429, None, headers)]
    )
    provider, _ = _make_provider(handler, max_retries=2, sleep=fake_sleep)
    with pytest.raises(ProviderRateLimited) as exc:
        await provider.get_competition_clubs("FL1")
    assert exc.value.retry_after == 60.0
    assert sleeps == [60.0, 60.0]


async def test_5xx_retries_then_provider_unavailable():
    handler = _Handler([(500, None, None), (500, None, None), (500, None, None)])
    provider, _ = _make_provider(handler, max_retries=2)
    with pytest.raises(ProviderUnavailable):
        await provider.get_competition_clubs("FL1")
    assert handler.count == 3


async def test_timeout_retries_then_provider_unavailable():
    request = httpx.Request("GET", "http://example.com")
    handler = _Handler([httpx.TimeoutException("timeout", request=request)] * 3)
    provider, _ = _make_provider(handler, max_retries=2)
    with pytest.raises(ProviderUnavailable):
        await provider.get_competition_clubs("FL1")
    assert handler.count == 3


async def test_network_error_retries_then_provider_unavailable():
    request = httpx.Request("GET", "http://example.com")
    handler = _Handler([httpx.ConnectError("réseau", request=request)] * 3)
    provider, _ = _make_provider(handler, max_retries=2)
    with pytest.raises(ProviderUnavailable):
        await provider.get_competition_clubs("FL1")
    assert handler.count == 3


async def test_success_after_temporary_failure():
    # Premier appel : 500 (pas de retry car max_retries=0) puis second appel : succès.
    handler = _Handler([(500, None, None), (200, _full_team_payload(), None)])
    provider, _ = _make_provider(handler, max_retries=0)
    with pytest.raises(ProviderUnavailable):
        await provider.get_competition_clubs("FL1")
    clubs = await provider.get_competition_clubs("FL1")
    assert len(clubs) == 1
    assert clubs[0].name == "Test FC"


async def test_invalid_json_provider_bad_response():
    handler = _Handler([(200, b"{not valid json", None)])
    provider, _ = _make_provider(handler)
    with pytest.raises(ProviderBadResponse):
        await provider.get_competition_clubs("FL1")


async def test_unexpected_structure_provider_bad_response():
    handler = _Handler([(200, {"not_teams": []}, None)])
    provider, _ = _make_provider(handler)
    with pytest.raises(ProviderBadResponse):
        await provider.get_competition_clubs("FL1")


async def test_api_key_absent_from_logs_and_exception_messages(caplog):
    caplog.set_level(logging.WARNING, logger="pitchside.provider")
    handler = _Handler([(403, None, None)])
    provider, _ = _make_provider(handler, api_key="secret-test-key-123")
    with pytest.raises(ProviderAccessDenied) as exc:
        await provider.get_competition_clubs("FL1")
    assert "secret-test-key-123" not in str(exc.value)
    assert "secret-test-key-123" not in caplog.text


def test_supported_competitions_non_empty():
    provider, _ = _make_provider(_Handler([]))
    codes = provider.supported_competitions()
    assert isinstance(codes, list) and len(codes) > 0
    assert set(codes) == {"PL", "DED", "PD", "SA", "BL1", "FL1", "CL"}


async def test_unsupported_code_raises_value_error_without_request():
    handler = _Handler([])
    provider, _ = _make_provider(handler)
    with pytest.raises(ValueError):
        await provider.get_competition_clubs("EC")
    assert handler.count == 0


def test_provider_name_is_nonempty_lowercase_without_space():
    provider, _ = _make_provider(_Handler([]))
    assert isinstance(provider.name, str) and provider.name
    assert provider.name == provider.name.lower()
    assert " " not in provider.name


# ===========================================================================
# Partie 2 — football-data.org spécifique
# ===========================================================================


@pytest.mark.parametrize("bad_code", ["EC", "WC", "SD", "SB", "BL2", "FL2", "EL", "ECL"])
async def test_unsupported_codes_raise_value_error_without_request(bad_code):
    handler = _Handler([])
    provider, _ = _make_provider(handler)
    with pytest.raises(ValueError):
        await provider.get_competition_clubs(bad_code)
    assert handler.count == 0


@pytest.mark.parametrize(
    "code,expected_id",
    [
        ("PL", 2021),
        ("DED", 2003),
        ("PD", 2014),
        ("SA", 2019),
        ("BL1", 2002),
        ("FL1", 2015),
        ("CL", 2001),
    ],
)
async def test_each_code_queries_correct_competition_id(code, expected_id):
    captured = []

    async def handler(request):
        captured.append(str(request.url))
        return httpx.Response(200, json={"teams": []})

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport)
    provider = FootballDataProvider(
        client=client, base_url=BASE_URL, api_key=TEST_API_KEY, min_interval=0.0
    )
    await provider.get_competition_clubs(code)
    assert any(f"/competitions/{expected_id}/teams" in url for url in captured)


async def test_limiter_imposes_min_interval_between_calls(monkeypatch):
    import provider.football_data as fd

    clock_now = [1000.0]
    monkeypatch.setattr(fd.time, "monotonic", lambda: clock_now[0])
    sleeps = []

    async def fake_sleep(delay):
        sleeps.append(delay)

    handler = _Handler([(200, {"teams": []}, None), (200, {"teams": []}, None)])
    provider, _ = _make_provider(handler, min_interval=5.0, sleep=fake_sleep)
    await provider.get_competition_clubs("FL1")
    await provider.get_competition_clubs("FL1")
    assert sleeps == [5.0]


async def test_field_mappings_area_name_to_country_venue_to_stadium():
    payload = {
        "teams": [
            {
                "id": 1,
                "name": "Test FC",
                "area": {"name": "Espagne"},
                "venue": {"name": "Stade Santiago"},
                "shortName": "TFC",
                "founded": 1990,
                "address": "1 Rue",
                "website": "https://x.com",
                "coach": {"name": "Coach Test"},
                "crest": "https://x.com/c.png",
                "squad": [],
            }
        ]
    }
    handler = _Handler([(200, payload, None)])
    provider, _ = _make_provider(handler)
    club = (await provider.get_competition_clubs("PD"))[0]
    assert club.country == "Espagne"
    assert club.stadium == "Stade Santiago"
    assert not hasattr(club, "crest_url")


async def test_tla_and_colors_mapped_from_payload_and_truncated():
    payload = {
        "teams": [
            {
                "id": 1,
                "name": "Test FC",
                "tla": "TFC",
                "clubColors": "Red / White",
            },
            {
                "id": 2,
                "name": "Long Fields FC",
                "tla": "A" * 25,
                "clubColors": "B" * 150,
            },
            {
                "id": 3,
                "name": "Empty Fields FC",
                "tla": "   ",
                "clubColors": "",
            },
        ]
    }
    handler = _Handler([(200, payload, None)])
    provider, _ = _make_provider(handler)
    clubs = await provider.get_competition_clubs("FL1")
    assert len(clubs) == 3
    assert clubs[0].tla == "TFC"
    assert clubs[0].colors == "Red / White"
    assert clubs[1].tla == "A" * 10
    assert clubs[1].colors == "B" * 100
    assert clubs[2].tla is None
    assert clubs[2].colors is None


async def test_crest_payload_field_is_ignored_no_crest_url_attribute():
    payload = {
        "teams": [
            {
                "id": 1,
                "name": "Test FC",
                "crest": "https://testfc.example.com/crest.png",
            }
        ]
    }
    handler = _Handler([(200, payload, None)])
    provider, _ = _make_provider(handler)
    club = (await provider.get_competition_clubs("FL1"))[0]
    assert not hasattr(club, "crest_url")
    assert not hasattr(ProviderClub, "crest_url")
    assert not hasattr(type(club), "crest_url")
    assert club.provider_id == "1"


# ===========================================================================
# Partie 3 — registre
# ===========================================================================


def test_get_clubs_provider_without_name_returns_football_data_provider():
    provider = get_clubs_provider()
    assert isinstance(provider, FootballDataProvider)
    assert provider.name == "football-data"


@pytest.mark.parametrize(
    "env_value",
    ["football-data", " Football-Data ", "FOOTBALL-DATA", "  football-data  "],
)
def test_clubs_provider_env_respected(monkeypatch, env_value):
    monkeypatch.setenv("CLUBS_PROVIDER", env_value)
    provider = get_clubs_provider()
    assert isinstance(provider, FootballDataProvider)


def test_unknown_provider_name_raises_value_error_citing_valid_names():
    with pytest.raises(ValueError) as exc:
        get_clubs_provider("n'existe-pas")
    assert "football-data" in str(exc.value)


class _FakeProvider:
    name = "fake-test"

    def supported_competitions(self):
        return []

    async def get_competition_clubs(self, competition_code):
        return []


def test_register_provider_adds_and_removed_cleanly(monkeypatch):
    import provider.registry as registry

    original = dict(registry._FACTORIES)
    monkeypatch.setattr(registry, "_FACTORIES", dict(original))

    def factory():
        return _FakeProvider()

    register_provider("Fake Test", factory)
    provider = get_clubs_provider("Fake Test")
    assert isinstance(provider, _FakeProvider)
    # _FACTORIES est restauré par monkeypatch à la fin du test (retrait propre)
