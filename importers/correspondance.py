"""Correspondance clubs football-data.org -> clubs locaux (ticket DB-04).

Lecture seule : aucun club n'est créé ni modifié en base. Le résultat est un
CSV de propositions (une ligne par club API) destiné à une validation humaine.
Aucune URL complète ni clé API n'est affichée.
"""

from __future__ import annotations

import asyncio
import csv
import os
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, TextIO

from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

import db
from importers.football_data_uk import validate_database_url
from provider.base import (
    ProviderAccessDenied,
    ProviderError,
    ProviderRateLimited,
    ProviderUnavailable,
)
from provider.football_data import FootballDataProvider

PROVIDER_NAME = FootballDataProvider.name
COMPETITIONS = ("PL", "PD", "BL1", "FL1", "SA")
CSV_HEADER = [
    "competition",
    "provider_id",
    "api_name",
    "api_short",
    "api_tla",
    "club_name",
    "country",
    "methode",
    "confiance",
    "matchs_concordants",
    "decision",
]
FINGERPRINT_MIN_MATCHES = 5
FINGERPRINT_MIN_SHARE = 0.9

_NAME_SIGLES = frozenset({"fc", "cf", "afc", "sc", "ac", "as"})
_CONFIDENCE_ORDER = (
    "deja_lie",
    "certain",
    "probable",
    "a_valider",
    "absent_de_la_base",
)
_RETAINED_CONFIDENCES = frozenset({"deja_lie", "certain", "probable"})


class CorrespondanceError(Exception):
    """Erreur bloquante de la commande de correspondance."""


# ---------------------------------------------------------------------------
# Normalisation et garde-fous CSV
# ---------------------------------------------------------------------------


def _strip_accents(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _replace_punctuation(value: str, *, include_symbols: bool) -> str:
    chars: list[str] = []
    for ch in value:
        category = unicodedata.category(ch)
        if category.startswith("P") or (include_symbols and category.startswith("S")):
            chars.append(" ")
        else:
            chars.append(ch)
    return "".join(chars)


def normalize_name(value: str | None) -> str:
    if value is None:
        return ""
    text = _strip_accents(str(value)).casefold()
    text = _replace_punctuation(text, include_symbols=True)
    tokens = [token for token in text.split() if token]
    tokens = [token for token in tokens if token not in _NAME_SIGLES]
    return " ".join(tokens)


def normalize_country(value: str | None) -> str:
    if value is None:
        return ""
    text = _strip_accents(str(value)).casefold()
    text = _replace_punctuation(text, include_symbols=False)
    return " ".join(text.split())


def neutralize_csv_cell(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    if text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def season_window(season: int) -> tuple[date, date]:
    return date(season, 7, 1), date(season + 1, 6, 30)


# ---------------------------------------------------------------------------
# Parsing des dates UTC
# ---------------------------------------------------------------------------


def _parse_api_utc_date(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    normalized = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    else:
        parsed = parsed.astimezone(timezone.utc)
    return parsed.date().isoformat()


def _local_match_utc_date(kickoff_utc: Any, match_date: Any) -> str:
    if isinstance(kickoff_utc, datetime):
        if kickoff_utc.tzinfo is None:
            dt = kickoff_utc.replace(tzinfo=timezone.utc)
        else:
            dt = kickoff_utc.astimezone(timezone.utc)
        return dt.date().isoformat()
    if isinstance(kickoff_utc, str) and kickoff_utc.strip():
        parsed = _parse_api_utc_date(kickoff_utc)
        if parsed is not None:
            return parsed
    if isinstance(match_date, datetime):
        return match_date.date().isoformat()
    if isinstance(match_date, date):
        return match_date.isoformat()
    return str(match_date)


# ---------------------------------------------------------------------------
# Fournisseur (appels API)
# ---------------------------------------------------------------------------


def _select_api_matches(raw_matches: Any) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    for match in raw_matches or []:
        competition_code = getattr(match, "competition_code", None)
        if competition_code not in COMPETITIONS:
            continue
        if getattr(match, "status", None) != "FINISHED":
            continue
        home_score = getattr(match, "home_score", None)
        away_score = getattr(match, "away_score", None)
        if home_score is None or away_score is None:
            continue
        home_team_id = getattr(match, "home_team_id", None)
        away_team_id = getattr(match, "away_team_id", None)
        if home_team_id is None or away_team_id is None:
            continue
        date_utc = _parse_api_utc_date(getattr(match, "utc_date", None))
        if date_utc is None:
            continue
        selected.append(
            {
                "competition_code": competition_code,
                "date_utc": date_utc,
                "home_team_id": str(home_team_id),
                "away_team_id": str(away_team_id),
                "home_score": home_score,
                "away_score": away_score,
            }
        )
    return selected


def _is_client_error_refusal(exc: ProviderError) -> bool:
    return str(exc).startswith("Requête refusée par le fournisseur (HTTP 4")


async def _collect_from_provider(
    provider: Any,
    owns_provider: bool,
    season: int,
    current_season: int,
    err_stream: TextIO,
) -> tuple[list[tuple[str, Any, str]], list[dict[str, Any]]]:
    try:
        clubs: list[tuple[str, Any, str]] = []
        seen_ids: set[str] = set()
        for code in COMPETITIONS:
            competition_clubs = await provider.get_competition_clubs(
                code, season=current_season
            )
            for club in competition_clubs or []:
                provider_id = getattr(club, "provider_id", None)
                if provider_id is None:
                    continue
                key = str(provider_id)
                if key in seen_ids:
                    continue
                seen_ids.add(key)
                clubs.append((code, club, key))

        raw_matches: list[Any] = []
        for code in COMPETITIONS:
            try:
                competition_matches = await provider.get_season_matches(code, season)
            except (ProviderRateLimited, ProviderUnavailable) as exc:
                raise CorrespondanceError(
                    f"Chargement des matchs impossible pour la compétition {code} "
                    f"(saison {season}) : {exc}"
                ) from None
            except ProviderAccessDenied:
                print(
                    f"Saison {season} : compétition {code} refusée par l'API "
                    "(HTTP 403) : correspondance par nom uniquement pour "
                    f"{code}.",
                    file=err_stream,
                )
                continue
            except ProviderError as exc:
                if not _is_client_error_refusal(exc):
                    raise
                print(
                    f"Saison {season} : compétition {code} refusée par l'API "
                    f"({exc}) : correspondance par nom uniquement pour "
                    f"{code}.",
                    file=err_stream,
                )
                continue
            raw_matches.extend(competition_matches or [])

        return clubs, _select_api_matches(raw_matches)
    finally:
        if owns_provider:
            await provider.aclose()


# ---------------------------------------------------------------------------
# Lecture seule de la base
# ---------------------------------------------------------------------------


def _create_read_engine(url: str) -> Engine:
    kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if url.lower().startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(url, **kwargs)


def _load_db_snapshot(
    url: str, season: int
) -> tuple[
    dict[int, dict[str, Any]],
    dict[str, int],
    list[dict[str, Any]],
]:
    engine = _create_read_engine(url)
    session: Session | None = None
    try:
        session = Session(bind=engine, autoflush=False, expire_on_commit=False)

        local_clubs: dict[int, dict[str, Any]] = {}
        for club_id, name, country in session.execute(
            select(db.Club.id, db.Club.name, db.Club.country)
        ).all():
            local_clubs[int(club_id)] = {
                "id": int(club_id),
                "name": name or "",
                "country": country or "",
                "norm_name": normalize_name(name),
                "norm_country": normalize_country(country),
            }

        external_by_provider_id: dict[str, int] = {}
        for club_id, provider_id in session.execute(
            select(db.ClubExternalId.club_id, db.ClubExternalId.provider_id).where(
                db.ClubExternalId.provider == PROVIDER_NAME
            )
        ).all():
            if provider_id is not None:
                external_by_provider_id[str(provider_id)] = int(club_id)

        local_matches: list[dict[str, Any]] = []
        rows = session.execute(
            select(
                db.Competition.code,
                db.Match.id,
                db.Match.home_club_id,
                db.Match.away_club_id,
                db.Match.home_score,
                db.Match.away_score,
                db.Match.kickoff_utc,
                db.Match.match_date,
            )
            .join(db.Season, db.Match.season_id == db.Season.id)
            .join(db.Competition, db.Season.competition_id == db.Competition.id)
            .where(
                db.Season.start_year == season,
                db.Competition.code.in_(COMPETITIONS),
                db.Match.status == "FINISHED",
            )
        ).all()
        for (
            competition_code,
            match_id,
            home_club_id,
            away_club_id,
            home_score,
            away_score,
            kickoff_utc,
            match_date,
        ) in rows:
            if home_score is None or away_score is None:
                continue
            local_matches.append(
                {
                    "competition_code": competition_code,
                    "match_id": int(match_id),
                    "home_club_id": int(home_club_id),
                    "away_club_id": int(away_club_id),
                    "home_score": home_score,
                    "away_score": away_score,
                    "date_utc": _local_match_utc_date(kickoff_utc, match_date),
                }
            )

        return local_clubs, external_by_provider_id, local_matches
    finally:
        if session is not None:
            try:
                session.rollback()
            except Exception:
                pass
            session.close()
        engine.dispose()


# ---------------------------------------------------------------------------
# Algorithme de rattachement
# ---------------------------------------------------------------------------


def _match_key(
    competition_code: Any, date_utc: Any, home_score: Any, away_score: Any
) -> tuple[Any, Any, Any, Any]:
    return (competition_code, date_utc, home_score, away_score)


def _fingerprint_votes(
    provider_id: str,
    api_matches: list[dict[str, Any]],
    local_matches_by_key: dict[tuple[Any, Any, Any, Any], list[dict[str, Any]]],
) -> tuple[Counter[int], int, int | None]:
    votes: Counter[int] = Counter()
    for match in api_matches:
        is_home = match["home_team_id"] == provider_id
        is_away = match["away_team_id"] == provider_id
        if not is_home and not is_away:
            continue
        key = _match_key(
            match["competition_code"],
            match["date_utc"],
            match["home_score"],
            match["away_score"],
        )
        local_side_clubs: set[int] = set()
        for local_match in local_matches_by_key.get(key, ()):
            if is_home:
                local_side_clubs.add(local_match["home_club_id"])
            else:
                local_side_clubs.add(local_match["away_club_id"])
        if len(local_side_clubs) == 1:
            votes[next(iter(local_side_clubs))] += 1

    total = sum(votes.values())
    top: int | None = None
    if votes:
        max_votes = max(votes.values())
        leaders = [club_id for club_id, count in votes.items() if count == max_votes]
        if len(leaders) == 1:
            top = leaders[0]
    return votes, total, top


def _resolve_club(
    *,
    api_club: Any,
    provider_id: str,
    local_clubs: dict[int, dict[str, Any]],
    external_by_provider_id: dict[str, int],
    api_matches: list[dict[str, Any]],
    local_matches_by_key: dict[tuple[Any, Any, Any, Any], list[dict[str, Any]]],
) -> dict[str, Any]:
    # 1. Identifiant externe déjà enregistré.
    if provider_id in external_by_provider_id:
        club_id = external_by_provider_id[provider_id]
        if club_id in local_clubs:
            return {
                "club_id": club_id,
                "methode": "identifiant",
                "confiance": "deja_lie",
                "matchs_concordants": 0,
            }

    # 2. Empreinte (résultats des matchs).
    votes, total, top = _fingerprint_votes(
        provider_id, api_matches, local_matches_by_key
    )
    decisive = False
    if total > 0 and top is not None and total >= FINGERPRINT_MIN_MATCHES:
        if (votes[top] / total) >= FINGERPRINT_MIN_SHARE:
            decisive = True

    # 3. Candidats par nom normalisé + pays normalisé.
    api_norm_name = normalize_name(getattr(api_club, "name", None))
    api_norm_country = normalize_country(getattr(api_club, "country", None))
    candidates: list[int] = []
    if api_norm_country:
        for club_id, info in local_clubs.items():
            if not info["norm_country"]:
                continue
            if (
                info["norm_name"] == api_norm_name
                and info["norm_country"] == api_norm_country
            ):
                candidates.append(club_id)

    # 4. Décision par club (avant contrôle global un-à-un).
    if decisive:
        assert top is not None
        if not candidates or set(candidates) == {top}:
            return {
                "club_id": top,
                "methode": "empreinte",
                "confiance": "certain",
                "matchs_concordants": total,
            }
        methode = "nom" if len(candidates) > 1 else "empreinte"
        return {
            "club_id": None,
            "methode": methode,
            "confiance": "a_valider",
            "matchs_concordants": total,
        }

    if len(candidates) == 1:
        candidate = candidates[0]
        if total > 0 and top != candidate:
            return {
                "club_id": None,
                "methode": "empreinte",
                "confiance": "a_valider",
                "matchs_concordants": total,
            }
        return {
            "club_id": candidate,
            "methode": "nom",
            "confiance": "probable",
            "matchs_concordants": total,
        }

    if len(candidates) > 1:
        return {
            "club_id": None,
            "methode": "nom",
            "confiance": "a_valider",
            "matchs_concordants": total,
        }

    if total > 0:
        return {
            "club_id": None,
            "methode": "empreinte",
            "confiance": "a_valider",
            "matchs_concordants": total,
        }

    return {
        "club_id": None,
        "methode": "aucune",
        "confiance": "absent_de_la_base",
        "matchs_concordants": 0,
    }


def _apply_one_to_one_control(rows: list[dict[str, Any]]) -> None:
    by_club: dict[int, list[int]] = defaultdict(list)
    for index, row in enumerate(rows):
        if (
            row["confiance"] in _RETAINED_CONFIDENCES
            and row["club_id"] is not None
        ):
            by_club[row["club_id"]].append(index)

    for indexes in by_club.values():
        if len(indexes) <= 1:
            continue
        deja_lie = [
            index for index in indexes if rows[index]["confiance"] == "deja_lie"
        ]
        if len(deja_lie) == 1:
            to_demote = [index for index in indexes if index != deja_lie[0]]
        else:
            to_demote = list(indexes)
        for index in to_demote:
            row = rows[index]
            row["confiance"] = "a_valider"
            row["club_id"] = None
            row["club_name"] = ""
            row["country"] = row["api_country"]


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


def run_correspondance(
    season: int,
    current_season: int,
    out_path: str | Path,
    *,
    database_url: str | None = None,
    provider: Any = None,
    out_stream: TextIO | None = None,
    err_stream: TextIO | None = None,
    allow_host: str | None = None,
) -> list[dict[str, str]]:
    out_stream = out_stream if out_stream is not None else sys.stdout
    err_stream = err_stream if err_stream is not None else sys.stderr
    destination = Path(out_path)

    if destination.exists():
        raise CorrespondanceError(
            f"Le fichier de sortie existe déjà : {destination}. Refus d'écraser."
        )

    raw_url = database_url if database_url is not None else os.environ.get("DATABASE_URL")
    url = validate_database_url(raw_url or "", allow_host=allow_host)

    owns_provider = provider is None
    active_provider = FootballDataProvider() if owns_provider else provider

    api_clubs, api_matches = asyncio.run(
        _collect_from_provider(
            active_provider, owns_provider, season, current_season, err_stream
        )
    )

    local_clubs, external_by_provider_id, local_matches = _load_db_snapshot(
        url, season
    )

    local_matches_by_key: dict[
        tuple[Any, Any, Any, Any], list[dict[str, Any]]
    ] = defaultdict(list)
    for local_match in local_matches:
        key = _match_key(
            local_match["competition_code"],
            local_match["date_utc"],
            local_match["home_score"],
            local_match["away_score"],
        )
        local_matches_by_key[key].append(local_match)

    internal_rows: list[dict[str, Any]] = []
    for competition_code, api_club, provider_id in api_clubs:
        decision = _resolve_club(
            api_club=api_club,
            provider_id=provider_id,
            local_clubs=local_clubs,
            external_by_provider_id=external_by_provider_id,
            api_matches=api_matches,
            local_matches_by_key=local_matches_by_key,
        )
        internal_rows.append(
            {
                "competition": competition_code,
                "provider_id": provider_id,
                "api_name": getattr(api_club, "name", None) or "",
                "api_short": getattr(api_club, "short_name", None) or "",
                "api_tla": getattr(api_club, "tla", None) or "",
                "api_country": getattr(api_club, "country", None) or "",
                "club_id": decision["club_id"],
                "club_name": "",
                "country": "",
                "methode": decision["methode"],
                "confiance": decision["confiance"],
                "matchs_concordants": decision["matchs_concordants"],
                "decision": "",
            }
        )

    _apply_one_to_one_control(internal_rows)

    for row in internal_rows:
        if row["confiance"] in _RETAINED_CONFIDENCES and row["club_id"] is not None:
            local = local_clubs.get(row["club_id"])
            if local is not None:
                row["club_name"] = local["name"]
                row["country"] = local["country"]
            else:
                row["confiance"] = "a_valider"
                row["club_id"] = None
                row["club_name"] = ""
                row["country"] = row["api_country"]
        else:
            row["club_name"] = ""
            row["country"] = row["api_country"]

    competition_rank = {code: index for index, code in enumerate(COMPETITIONS)}
    internal_rows.sort(
        key=lambda row: (
            competition_rank.get(row["competition"], len(COMPETITIONS)),
            row["api_name"].casefold(),
            row["provider_id"],
        )
    )

    rows: list[dict[str, str]] = []
    for row in internal_rows:
        rows.append(
            {
                "competition": neutralize_csv_cell(row["competition"]),
                "provider_id": neutralize_csv_cell(row["provider_id"]),
                "api_name": neutralize_csv_cell(row["api_name"]),
                "api_short": neutralize_csv_cell(row["api_short"]),
                "api_tla": neutralize_csv_cell(row["api_tla"]),
                "club_name": neutralize_csv_cell(row["club_name"]),
                "country": neutralize_csv_cell(row["country"]),
                "methode": neutralize_csv_cell(row["methode"]),
                "confiance": neutralize_csv_cell(row["confiance"]),
                "matchs_concordants": neutralize_csv_cell(
                    str(int(row["matchs_concordants"]))
                ),
                "decision": neutralize_csv_cell(row["decision"]),
            }
        )

    try:
        with destination.open("x", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(CSV_HEADER)
            for row in rows:
                writer.writerow([row[column] for column in CSV_HEADER])
    except FileExistsError:
        raise CorrespondanceError(
            f"Le fichier de sortie existe déjà : {destination}. Refus d'écraser."
        ) from None

    counts = Counter(row["confiance"] for row in internal_rows)
    for status in _CONFIDENCE_ORDER:
        print(f"{status}: {counts.get(status, 0)}", file=out_stream)

    return rows
