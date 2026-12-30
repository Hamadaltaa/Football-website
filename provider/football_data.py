"""Fournisseur de clubs football-data.org v4.

Implémentation autonome : ne dépend ni de main.py ni de db.py, et n'effectue
aucun appel réseau à l'import ou à la construction.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
import urllib.parse
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from .base import (
    ProviderAccessDenied,
    ProviderBadResponse,
    ProviderClub,
    ProviderError,
    ProviderMatch,
    ProviderPlayer,
    ProviderRateLimited,
    ProviderStandingRow,
    ProviderStandings,
    ProviderUnavailable,
)

logger = logging.getLogger("pitchside.provider")

DEFAULT_BASE_URL = "https://api.football-data.org/v4"
DEFAULT_MIN_INTERVAL = 7.0
DEFAULT_TIMEOUT = 12.0
DEFAULT_MAX_RETRIES = 2

BACKOFF_BASE_SECONDS = 1.0
BACKOFF_MAX_SECONDS = 30.0
RETRY_AFTER_MAX_SECONDS = 60.0

# Limites alignées sur les colonnes de db.py.
_CLUB_LIMITS = {
    "name": 120,
    "short_name": 60,
    "country": 80,
    "address": 255,
    "stadium": 120,
    "website": 255,
    "coach": 120,
    "coach_nationality": 80,
    "tla": 10,
    "colors": 100,
}
_PLAYER_LIMITS = {
    "name": 120,
    "position": 20,
    "nationality": 80,
}


class _RequestLimiter:
    """Sérialise les appels sortants avec un intervalle minimum."""

    def __init__(
        self,
        min_interval: float,
        sleep: Callable[[float], Awaitable[Any]],
    ) -> None:
        self.min_interval = max(0.0, min_interval)
        self._sleep = sleep
        self._lock = asyncio.Lock()
        self._last_request = 0.0

    async def wait_turn(self) -> None:
        async with self._lock:
            delay = self.min_interval - (time.monotonic() - self._last_request)
            if delay > 0:
                await self._sleep(delay)
            self._last_request = time.monotonic()


def _clean_text(value: Any, max_length: int) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if len(text) > max_length:
        text = text[:max_length]
    return text


def _parse_positive_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            parsed = int(text)
        except ValueError:
            return None
        return parsed if parsed > 0 else None
    return None


def _parse_founded(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return int(text)
        except ValueError:
            return None
    return None


def _parse_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        pass
    normalized = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
    try:
        return datetime.fromisoformat(normalized).date()
    except ValueError:
        return None


def _parse_retry_after(value: str | None) -> float | None:
    """Parse Retry-After (secondes ou date HTTP), plafonné à 60 s."""
    if value is None:
        return None
    raw = value.strip()
    if not raw:
        return None
    delay: float | None = None
    try:
        delay = float(raw)
    except ValueError:
        try:
            target = parsedate_to_datetime(raw)
        except (TypeError, ValueError):
            return None
        if target.tzinfo is None:
            target = target.replace(tzinfo=timezone.utc)
        delay = (target - datetime.now(timezone.utc)).total_seconds()
    if delay < 0:
        delay = 0.0
    return min(delay, RETRY_AFTER_MAX_SECONDS)


def _backoff_delay(attempt: int) -> float:
    return min(BACKOFF_BASE_SECONDS * (2**attempt), BACKOFF_MAX_SECONDS)


def _safe_logo_url(value: Any) -> str | None:
    """URL de logo fournie par le fournisseur, uniquement si HTTPS absolue valide.

    Retourne l'adresse telle quelle (sans téléchargement, copie, ré-encodage ni
    proxy), ou None si la valeur est absente, non textuelle ou malformée.
    """
    if not isinstance(value, str):
        return None
    candidate = value.strip()
    if not candidate:
        return None
    try:
        parsed = urllib.parse.urlsplit(candidate)
    except ValueError:
        return None
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return None
    return candidate


def _as_dict(value: Any) -> dict[str, Any]:
    """Sous-objet JSON sûr : dict vide si absent ou malformé."""
    return value if isinstance(value, dict) else {}


def _team_id(team: Any) -> int | None:
    """Identifiant numérique d'équipe, None si absent ou malformé."""
    if not isinstance(team, dict):
        return None
    value = team.get("id")
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _shootout_int(value: Any) -> int | None:
    """Entier strict (bool exclu), None sinon."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def split_shootout_score(
    score: Any,
) -> tuple[int | None, int | None, int | None, int | None]:
    """Sépare les tirs au but du score fourni par football-data.org.

    Retourne ``(home, away, home_penalties, away_penalties)``.

    Hors séance de tirs au but (``duration != "PENALTY_SHOOTOUT"``), retourne
    ``fullTime.home``, ``fullTime.away``, ``None``, ``None`` tels quels, même
    si les valeurs ne sont pas des entiers.

    En cas de séance de tirs au but (``duration == "PENALTY_SHOOTOUT"``) :

    - ``penalties`` est exposé dans les deux derniers éléments uniquement si
      ``home`` et ``away`` sont tous deux des entiers stricts valides (sinon
      ``(None, None)``).
    - Si ``fullTime`` et ``penalties`` sont des entiers stricts valides et que
      ``fullTime - penalties`` est positif ou nul des deux côtés, retourne ce
      score ajusté accompagné des tirs au but.
    - Sinon, si ``regularTime`` contient deux entiers stricts valides, retourne
      ``regularTime + extraTime`` (un côté ``extraTime`` absent ou non entier
      strict compte pour 0) avec les tirs au but.
    - Sinon, retourne ``None, None`` avec les tirs au but ; ne retombe jamais
      sur ``fullTime``.

    Ne lève jamais d'exception.
    """
    score_dict = _as_dict(score)
    if score_dict.get("duration") != "PENALTY_SHOOTOUT":
        full_time = _as_dict(score_dict.get("fullTime"))
        return full_time.get("home"), full_time.get("away"), None, None

    penalties = _as_dict(score_dict.get("penalties"))
    ph = _shootout_int(penalties.get("home"))
    pa = _shootout_int(penalties.get("away"))
    out_penalties = (ph, pa) if ph is not None and pa is not None else (None, None)

    # Branche 1 : soustraction fullTime - penalties si cohérente.
    full_time = _as_dict(score_dict.get("fullTime"))
    fh = _shootout_int(full_time.get("home"))
    fa = _shootout_int(full_time.get("away"))
    if ph is not None and pa is not None and fh is not None and fa is not None:
        adj_h = fh - ph
        adj_a = fa - pa
        if adj_h >= 0 and adj_a >= 0:
            return adj_h, adj_a, ph, pa

    # Branche 2 : regularTime + extraTime (extraTime absent/malformé = 0).
    regular_time = _as_dict(score_dict.get("regularTime"))
    rh = _shootout_int(regular_time.get("home"))
    ra = _shootout_int(regular_time.get("away"))
    if rh is not None and ra is not None:
        extra_time = _as_dict(score_dict.get("extraTime"))
        eh = _shootout_int(extra_time.get("home"))
        ea = _shootout_int(extra_time.get("away"))
        if eh is None:
            eh = 0
        if ea is None:
            ea = 0
        return rh + eh, ra + ea, out_penalties[0], out_penalties[1]

    # Branche 3 : aucune source fiable, jamais de repli sur fullTime.
    return None, None, out_penalties[0], out_penalties[1]


def _utc_date_to_timestamp(utc_date: Any) -> int | None:
    if not isinstance(utc_date, str) or not utc_date:
        return None
    try:
        dt = datetime.fromisoformat(utc_date.replace("Z", "+00:00"))
        return int(dt.timestamp())
    except ValueError:
        return None


def _current_season() -> int:
    """Saison football en cours : nouvelle saison à partir de juillet (UTC)."""
    now = datetime.now(timezone.utc)
    return now.year if now.month >= 7 else now.year - 1


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


class FootballDataProvider:
    """Fournisseur de clubs basé sur l'API football-data.org v4."""

    name = "football-data"

    # Codes Pitchside -> identifiants football-data.org v4 (plan gratuit).
    _COMPETITION_IDS: dict[str, int] = {
        "PL": 2021,
        "DED": 2003,        "PD": 2014,
        "SA": 2019,
        "BL1": 2002,
        "FL1": 2015,
        "CL": 2001,
    }
    _CODE_BY_ID: dict[int, str] = {v: k for k, v in _COMPETITION_IDS.items()}

    def __init__(
        self,
        client: httpx.AsyncClient | None = None,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        min_interval: float | None = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        sleep: Callable[[float], Awaitable[Any]] | None = None,
        timeout: float | None = None,
        limiter: Any | None = None,
    ) -> None:
        if base_url is None:
            raw_base = (os.getenv("API_BASE_URL") or DEFAULT_BASE_URL).strip()
            base_url = raw_base or DEFAULT_BASE_URL
        self.base_url = base_url.rstrip("/")

        if api_key is None:
            api_key = os.getenv("FOOTBALL_DATA_API_KEY", "")
        self._api_key = str(api_key).strip()

        if min_interval is None:
            min_interval = max(0.0, _env_float("API_MIN_INTERVAL", DEFAULT_MIN_INTERVAL))
        self.min_interval = max(0.0, float(min_interval))

        self.max_retries = max(0, int(max_retries))
        self._sleep: Callable[[float], Awaitable[Any]] = sleep or asyncio.sleep

        if timeout is None:
            timeout = _env_float("REQUEST_TIMEOUT", DEFAULT_TIMEOUT)
        self.timeout = float(timeout)

        self._owns_client = client is None
        if client is None:
            client = httpx.AsyncClient(timeout=httpx.Timeout(self.timeout))
        self._client = client
        if limiter is None:
            limiter = _RequestLimiter(self.min_interval, self._sleep)
        self._limiter = limiter
        self._closed = False

    def supported_competitions(self) -> list[str]:
        return list(self._COMPETITION_IDS)

    async def aclose(self) -> None:
        """Ferme le client HTTP créé par ce fournisseur (pas un client injecté)."""
        if self._closed:
            return
        self._closed = True
        if self._owns_client:
            await self._client.aclose()

    async def __aenter__(self) -> FootballDataProvider:
        return self

    async def __aexit__(self, *_exc_info: Any) -> None:
        await self.aclose()

    async def get_competition_clubs(self, competition_code: str) -> list[ProviderClub]:
        if not isinstance(competition_code, str) or competition_code not in self._COMPETITION_IDS:
            valid = ", ".join(self._COMPETITION_IDS)
            raise ValueError(
                f"Compétition inconnue: {competition_code!r}. Codes valides: {valid}"
            )
        competition_id = self._COMPETITION_IDS[competition_code]
        payload = await self._fetch_teams(competition_id)
        return self._parse_clubs(payload, competition_code)

    async def get_club(self, team_id: int) -> ProviderClub | None:
        """Club normalisé pour un identifiant d'équipe football-data.org."""
        club_id = _parse_positive_int(team_id)
        if club_id is None:
            raise ValueError(f"Identifiant d'équipe invalide: {team_id!r}")
        try:
            payload = await self._get(f"/teams/{club_id}")
        except ProviderError as exc:
            if "(HTTP 404)" in str(exc):
                return None
            raise
        # football-data.org renvoie l'objet équipe directement à la racine
        # (sans enveloppe "teams") ; on réutilise le parsing des clubs.
        clubs = self._parse_clubs({"teams": [payload]}, "team")
        return clubs[0] if clubs else None

    async def get_matches(
        self,
        competition_codes: list[str],
        date_from: date,
        date_to: date,
    ) -> list[ProviderMatch]:
        """Matchs normalisés sur une fenêtre de dates, en un seul appel HTTP."""
        selected_ids: list[int] = []
        seen_ids: set[int] = set()
        for code in competition_codes or []:
            if not isinstance(code, str):
                continue
            competition_id = self._COMPETITION_IDS.get(code)
            if competition_id is None or competition_id in seen_ids:
                continue
            seen_ids.add(competition_id)
            selected_ids.append(competition_id)

        if not selected_ids:
            return []

        params = {
            "dateFrom": date_from.isoformat(),
            # football-data.org v4 filtre dateFrom <= utcDate < dateTo : la borne
            # dateTo est exclusive (dateFrom == dateTo sur un même jour renvoie 0).
            # On envoie donc date_to + 1 jour pour inclure le jour date_to.
            "dateTo": (date_to + timedelta(days=1)).isoformat(),
            "competitions": ",".join(str(competition_id) for competition_id in selected_ids),
        }
        payload = await self._get("/matches", params)

        raw_matches = payload.get("matches")
        if not isinstance(raw_matches, list):
            raw_matches = []

        matches: list[ProviderMatch] = []
        for item in raw_matches:
            if not isinstance(item, dict):
                logger.warning("Match ignoré (entrée non objet)")
                continue
            competition = _as_dict(item.get("competition"))
            competition_code = self._CODE_BY_ID.get(competition.get("id"))
            if competition_code is None:
                logger.warning(
                    "Match ignoré (compétition non prise en charge) competition_id=%s",
                    competition.get("id"),
                )
                continue
            raw_utc_date = item.get("utcDate")
            utc_date = raw_utc_date.strip() if isinstance(raw_utc_date, str) else ""
            if not utc_date:
                logger.debug("Match ignoré (date UTC absente, non textuelle ou vide)")
                continue
            matches.append(self._parse_match(item, competition_code, utc_date))

        matches.sort(key=lambda match: _utc_date_to_timestamp(match.utc_date) or 0)
        return matches

    async def get_head2head(
        self,
        match_id: int,
        limit: int = 50,
    ) -> list[ProviderMatch]:
        """Matchs normalisés de l'historique entre les deux équipes d'un match."""
        parsed_match_id = _parse_positive_int(match_id)
        if parsed_match_id is None:
            return []
        try:
            limit_value = int(limit)
        except (TypeError, ValueError):
            limit_value = 50
        clamped_limit = max(1, min(50, limit_value))

        payload = await self._get(
            f"/matches/{parsed_match_id}/head2head",
            {"limit": clamped_limit},
        )

        raw_matches = payload.get("matches")
        if not isinstance(raw_matches, list):
            raw_matches = []

        matches: list[ProviderMatch] = []
        for item in raw_matches:
            if not isinstance(item, dict):
                logger.warning("Match ignoré (entrée non objet)")
                continue
            competition = _as_dict(item.get("competition"))
            competition_code = self._CODE_BY_ID.get(competition.get("id"))
            if competition_code is None:
                raw_code = competition.get("code")
                if isinstance(raw_code, str) and raw_code.strip():
                    competition_code = raw_code.strip()
                else:
                    raw_competition_id = competition.get("id")
                    if (
                        isinstance(raw_competition_id, int)
                        and not isinstance(raw_competition_id, bool)
                    ):
                        competition_code = str(raw_competition_id)
                    else:
                        competition_code = "UNKNOWN"
            raw_utc_date = item.get("utcDate")
            utc_date = raw_utc_date.strip() if isinstance(raw_utc_date, str) else ""
            if not utc_date:
                logger.debug("Match ignoré (date UTC absente, non textuelle ou vide)")
                continue
            matches.append(self._parse_match(item, competition_code, utc_date))

        matches.sort(
            key=lambda match: _utc_date_to_timestamp(match.utc_date) or 0,
            reverse=True,
        )
        return matches

    async def get_match(self, match_id: int) -> ProviderMatch | None:
        """Match normalisé pour un identifiant de match football-data.org."""
        parsed_match_id = _parse_positive_int(match_id)
        if parsed_match_id is None:
            return None

        payload = await self._get(f"/matches/{parsed_match_id}")
        if not isinstance(payload, dict):
            return None

        competition = _as_dict(payload.get("competition"))
        competition_id = competition.get("id")
        if isinstance(competition_id, bool):
            competition_code = None
        else:
            competition_code = self._CODE_BY_ID.get(competition_id)
        if competition_code is None:
            logger.warning(
                "Match ignoré (compétition non prise en charge) competition_id=%s",
                competition_id,
            )
            return None

        raw_utc_date = payload.get("utcDate")
        utc_date = raw_utc_date.strip() if isinstance(raw_utc_date, str) else ""
        if not utc_date:
            logger.debug("Match ignoré (date UTC absente, non textuelle ou vide)")
            return None

        return self._parse_match(payload, competition_code, utc_date)

    async def get_team_matches(
        self,
        team_id: int,
        date_from: date,
        date_to: date,
    ) -> list[ProviderMatch]:
        """Matchs normalisés d'une équipe sur une fenêtre de dates inclusive."""
        club_id = _parse_positive_int(team_id)
        if club_id is None:
            raise ValueError(f"Identifiant d'équipe invalide: {team_id!r}")

        params = {
            "dateFrom": date_from.isoformat(),
            # Même sémantique que get_matches : la borne dateTo de l'API est
            # exclusive, on envoie donc date_to + 1 jour pour inclure date_to.
            "dateTo": (date_to + timedelta(days=1)).isoformat(),
        }
        payload = await self._get(f"/teams/{club_id}/matches", params)

        raw_matches = payload.get("matches")
        if not isinstance(raw_matches, list):
            raw_matches = []

        matches: list[ProviderMatch] = []
        for item in raw_matches:
            if not isinstance(item, dict):
                logger.warning("Match ignoré (entrée non objet)")
                continue
            competition = _as_dict(item.get("competition"))
            competition_code = self._CODE_BY_ID.get(competition.get("id"))
            if competition_code is None:
                logger.warning(
                    "Match ignoré (compétition non prise en charge) competition_id=%s",
                    competition.get("id"),
                )
                continue
            raw_utc_date = item.get("utcDate")
            utc_date = raw_utc_date.strip() if isinstance(raw_utc_date, str) else ""
            if not utc_date:
                logger.debug("Match ignoré (date UTC absente, non textuelle ou vide)")
                continue
            matches.append(self._parse_match(item, competition_code, utc_date))

        matches.sort(key=lambda match: _utc_date_to_timestamp(match.utc_date) or 0)
        return matches

    async def get_standings(
        self, code: str, season: int | None = None
    ) -> ProviderStandings:
        """Classement normalisé d'une compétition pour une saison."""
        if not isinstance(code, str) or code not in self._COMPETITION_IDS:
            valid = ", ".join(self._COMPETITION_IDS)
            raise ValueError(
                f"Compétition inconnue: {code!r}. Codes valides: {valid}"
            )
        competition_id = self._COMPETITION_IDS[code]
        params: dict[str, Any] | None = {"season": season} if season is not None else None
        payload = await self._get(f"/competitions/{competition_id}/standings", params)

        effective_season = season if season is not None else _current_season()
        competition_logo = _safe_logo_url(
            _as_dict(payload.get("competition")).get("emblem")
        )

        tables = payload.get("standings")
        if not isinstance(tables, list):
            tables = []
        total_table = next(
            (
                table
                for table in tables
                if isinstance(table, dict) and table.get("type") == "TOTAL"
            ),
            None,
        )

        rows: list[ProviderStandingRow] = []
        if total_table is not None:
            raw_table = total_table.get("table")
            if not isinstance(raw_table, list):
                raw_table = []
            for item in raw_table:
                if not isinstance(item, dict):
                    continue
                team = _as_dict(item.get("team"))
                position = item.get("position")
                if isinstance(position, bool) or not isinstance(position, int):
                    logger.warning(
                        "Ligne de classement ignorée (position invalide) competition=%s team_id=%s",
                        code,
                        _team_id(team),
                    )
                    continue
                raw_team_name = team.get("name")
                team_name = raw_team_name.strip() if isinstance(raw_team_name, str) else ""
                if not team_name:
                    logger.warning(
                        "Ligne de classement ignorée (nom d'équipe invalide) competition=%s team_id=%s",
                        code,
                        _team_id(team),
                    )
                    continue
                rows.append(
                    ProviderStandingRow(
                        position=position,
                        team_name=team_name,
                        team_tla=team.get("tla"),
                        team_logo=_safe_logo_url(team.get("crest")),
                        played=item.get("playedGames"),
                        won=item.get("won"),
                        draw=item.get("draw"),
                        lost=item.get("lost"),
                        goals_for=item.get("goalsFor"),
                        goals_against=item.get("goalsAgainst"),
                        goal_difference=item.get("goalDifference"),
                        points=item.get("points"),
                        team_id=_team_id(team),
                        form=item.get("form"),
                        description=total_table.get("stage"),
                    )
                )

        return ProviderStandings(
            competition_code=code,
            season=effective_season,
            competition_logo=competition_logo,
            rows=rows,
        )

    def _parse_match(
        self,
        item: dict[str, Any],
        competition_code: str,
        utc_date: str,
    ) -> ProviderMatch:
        home_team = _as_dict(item.get("homeTeam"))
        away_team = _as_dict(item.get("awayTeam"))
        competition = _as_dict(item.get("competition"))
        score = _as_dict(item.get("score"))
        home_score, away_score, home_penalties, away_penalties = (
            split_shootout_score(score)
        )
        status = item.get("status") or "SCHEDULED"
        raw_id = item.get("id")
        return ProviderMatch(
            provider_id=str(raw_id) if raw_id is not None else "",
            competition_code=competition_code,
            utc_date=utc_date,
            status=status,
            matchday=item.get("matchday"),
            home_name=home_team.get("name"),
            home_tla=home_team.get("tla"),
            home_logo=_safe_logo_url(home_team.get("crest")),
            away_name=away_team.get("name"),
            away_tla=away_team.get("tla"),
            away_logo=_safe_logo_url(away_team.get("crest")),
            home_score=home_score,
            away_score=away_score,
            home_penalties=home_penalties,
            away_penalties=away_penalties,
            minute=item.get("minute"),
            competition_logo=_safe_logo_url(competition.get("emblem")),
            home_team_id=_team_id(home_team),
            away_team_id=_team_id(away_team),
            venue=item.get("venue"),
        )

    def _build_headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self._api_key:
            headers["X-Auth-Token"] = self._api_key
        return headers

    async def _get(self, path: str, params: dict | None = None) -> dict:
        url = f"{self.base_url}{path}"
        headers = self._build_headers()
        attempts = self.max_retries + 1

        for attempt in range(attempts):
            await self._limiter.wait_turn()
            try:
                response = await self._client.get(url, headers=headers, params=params)
            except httpx.TimeoutException:
                logger.warning(
                    "Timeout fournisseur path=%s tentative=%s/%s",
                    path,
                    attempt + 1,
                    attempts,
                )
                if attempt >= attempts - 1:
                    raise ProviderUnavailable(
                        "Le fournisseur ne répond pas à temps."
                    ) from None
                await self._sleep(_backoff_delay(attempt))
                continue
            except httpx.RequestError:
                logger.warning(
                    "Erreur réseau fournisseur path=%s tentative=%s/%s",
                    path,
                    attempt + 1,
                    attempts,
                )
                if attempt >= attempts - 1:
                    raise ProviderUnavailable(
                        "Erreur réseau lors de l'appel au fournisseur."
                    ) from None
                await self._sleep(_backoff_delay(attempt))
                continue

            status = response.status_code

            if status == 403:
                logger.error(
                    "Accès refusé par le fournisseur path=%s",
                    path,
                )
                raise ProviderAccessDenied("Accès refusé par le fournisseur.")

            if status == 429:
                retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                logger.warning(
                    "Limite de débit fournisseur path=%s tentative=%s/%s retry_after=%s",
                    path,
                    attempt + 1,
                    attempts,
                    retry_after,
                )
                error = ProviderRateLimited(
                    "Limite de débit du fournisseur atteinte.",
                    retry_after=retry_after,
                )
                if attempt >= attempts - 1:
                    raise error
                delay = (
                    retry_after
                    if retry_after is not None
                    else _backoff_delay(attempt)
                )
                await self._sleep(delay)
                continue

            if 500 <= status <= 599:
                logger.warning(
                    "Erreur serveur fournisseur path=%s status=%s tentative=%s/%s",
                    path,
                    status,
                    attempt + 1,
                    attempts,
                )
                if attempt >= attempts - 1:
                    raise ProviderUnavailable(
                        f"Fournisseur indisponible (HTTP {status})."
                    )
                await self._sleep(_backoff_delay(attempt))
                continue

            if 400 <= status <= 499:
                # Autres 4xx (hors 403/429) : erreur cliente définitive, non réessayée.
                logger.error(
                    "Erreur cliente fournisseur path=%s status=%s",
                    path,
                    status,
                )
                raise ProviderError(f"Requête refusée par le fournisseur (HTTP {status}).")

            if not 200 <= status <= 299:
                logger.error(
                    "Statut HTTP inattendu fournisseur path=%s status=%s",
                    path,
                    status,
                )
                raise ProviderBadResponse(
                    f"Statut HTTP inattendu du fournisseur (HTTP {status})."
                )

            try:
                payload = response.json()
            except ValueError:
                logger.error(
                    "JSON invalide fournisseur path=%s",
                    path,
                )
                raise ProviderBadResponse(
                    "Réponse JSON invalide du fournisseur."
                ) from None

            if not isinstance(payload, dict):
                logger.error(
                    "Structure invalide fournisseur path=%s",
                    path,
                )
                raise ProviderBadResponse(
                    "Structure de réponse invalide du fournisseur."
                )
            return payload

        # Inatteignable : la boucle lève toujours après la dernière tentative.
        raise ProviderUnavailable("Fournisseur indisponible.")

    async def _fetch_teams(self, competition_id: int) -> dict[str, Any]:
        payload = await self._get(f"/competitions/{competition_id}/teams")
        if not isinstance(payload.get("teams"), list):
            logger.error(
                "Structure invalide fournisseur competition_id=%s",
                competition_id,
            )
            raise ProviderBadResponse(
                "Structure de réponse invalide du fournisseur."
            )
        return payload

    def _parse_clubs(self, payload: dict[str, Any], competition_code: str) -> list[ProviderClub]:
        clubs: list[ProviderClub] = []
        seen_ids: set[int] = set()

        for raw_team in payload.get("teams", []):
            if not isinstance(raw_team, dict):
                logger.warning(
                    "Club ignoré (entrée non objet) competition=%s",
                    competition_code,
                )
                continue

            club_id = _parse_positive_int(raw_team.get("id"))
            if club_id is None:
                logger.warning(
                    "Club ignoré (id invalide) competition=%s",
                    competition_code,
                )
                continue
            if club_id in seen_ids:
                logger.warning(
                    "Club ignoré (doublon) competition=%s provider_id=%s",
                    competition_code,
                    club_id,
                )
                continue

            name = _clean_text(raw_team.get("name"), _CLUB_LIMITS["name"])
            if name is None:
                logger.warning(
                    "Club ignoré (nom absent) competition=%s provider_id=%s",
                    competition_code,
                    club_id,
                )
                continue

            seen_ids.add(club_id)

            area = raw_team.get("area")
            country = (
                _clean_text(area.get("name"), _CLUB_LIMITS["country"])
                if isinstance(area, dict)
                else None
            )

            stadium = self._extract_stadium(raw_team.get("venue"))

            coach = raw_team.get("coach")
            if isinstance(coach, dict):
                coach_name = _clean_text(coach.get("name"), _CLUB_LIMITS["coach"])
                coach_nationality = _clean_text(
                    coach.get("nationality"),
                    _CLUB_LIMITS["coach_nationality"],
                )
            else:
                coach_name = None
                coach_nationality = None

            players = self._parse_players(raw_team.get("squad"), club_id)

            clubs.append(
                ProviderClub(
                    provider_id=str(club_id),
                    name=name,
                    short_name=_clean_text(
                        raw_team.get("shortName"), _CLUB_LIMITS["short_name"]
                    ),
                    country=country,
                    founded=_parse_founded(raw_team.get("founded")),
                    address=_clean_text(
                        raw_team.get("address"), _CLUB_LIMITS["address"]
                    ),
                    stadium=stadium,
                    website=_clean_text(
                        raw_team.get("website"), _CLUB_LIMITS["website"]
                    ),
                    coach=coach_name,
                    coach_nationality=coach_nationality,
                    tla=_clean_text(raw_team.get("tla"), _CLUB_LIMITS["tla"]),
                    colors=_clean_text(
                        raw_team.get("clubColors"), _CLUB_LIMITS["colors"]
                    ),
                    logo=_safe_logo_url(raw_team.get("crest")),
                    players=players,
                )
            )

        return clubs

    @staticmethod
    def _extract_stadium(value: Any) -> str | None:
        if isinstance(value, str):
            return _clean_text(value, _CLUB_LIMITS["stadium"])
        if isinstance(value, dict):
            return _clean_text(value.get("name"), _CLUB_LIMITS["stadium"])
        return None

    def _parse_players(self, raw_squad: Any, club_id: int) -> tuple[ProviderPlayer, ...]:
        if not isinstance(raw_squad, list):
            if raw_squad is not None:
                logger.warning(
                    "Effectif ignoré (non liste) provider_id=%s",
                    club_id,
                )
            return ()

        players: list[ProviderPlayer] = []
        seen_ids: set[int] = set()

        for raw_player in raw_squad:
            if not isinstance(raw_player, dict):
                logger.warning(
                    "Joueur ignoré (entrée non objet) club=%s",
                    club_id,
                )
                continue

            player_id = _parse_positive_int(raw_player.get("id"))
            if player_id is None:
                logger.warning(
                    "Joueur ignoré (id invalide) club=%s",
                    club_id,
                )
                continue

            name = _clean_text(raw_player.get("name"), _PLAYER_LIMITS["name"])
            if name is None:
                logger.warning(
                    "Joueur ignoré (nom absent) club=%s provider_id=%s",
                    club_id,
                    player_id,
                )
                continue

            if player_id in seen_ids:
                logger.warning(
                    "Joueur ignoré (doublon) club=%s provider_id=%s",
                    club_id,
                    player_id,
                )
                continue

            seen_ids.add(player_id)
            players.append(
                ProviderPlayer(
                    provider_id=str(player_id),
                    name=name,
                    position=_clean_text(
                        raw_player.get("position"), _PLAYER_LIMITS["position"]
                    ),
                    date_of_birth=_parse_date(raw_player.get("dateOfBirth")),
                    nationality=_clean_text(
                        raw_player.get("nationality"),
                        _PLAYER_LIMITS["nationality"],
                    ),
                )
            )

        return tuple(players)


def create_provider(**kwargs: Any) -> FootballDataProvider:
    """Fabrique enregistrée dans le registre pour ce fournisseur."""
    return FootballDataProvider(**kwargs)

