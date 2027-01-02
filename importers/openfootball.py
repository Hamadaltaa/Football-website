"""Lecture et conversion des fichiers JSON openfootball (ticket DB-06).

Ce module se limite à la lecture locale (JSON openfootball + référentiel
``openfootball_clubs.csv`` en lecture seule) et à la conversion vers les
dataclasses normalisées de :mod:`importers.core`. Toute écriture en base est
déléguée à ``core``. Aucun accès réseau.
"""

from __future__ import annotations

import csv
import json
import re
from datetime import date, datetime, time as dt_time, timedelta, timezone
from pathlib import Path
from typing import Any

from competitions import get_competition
from importers import core

PROVIDER = "openfootball"
SOURCE = PROVIDER

LEAGUES: dict[str, tuple[str, str]] = {
    "en.1": ("PL", "Europe/London"),
    "es.1": ("PD", "Europe/Madrid"),
    "de.1": ("BL1", "Europe/Berlin"),
    "it.1": ("SA", "Europe/Rome"),
    "fr.1": ("FL1", "Europe/Paris"),
}

DEFAULT_CLUBS_PATH = Path(__file__).resolve().parent / "openfootball_clubs.csv"

ImporterError = core.ImporterError

_OPENFOOTBALL_HEADER_ALIASES = {"openfootball_name", "name", "source_name"}
_CLUB_HEADER_ALIASES = {"club_name"}
_COUNTRY_HEADER_ALIASES = {"country"}

_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")
_MATCHDAY_RE = re.compile(r"Matchday\s+(\d+)", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Référentiel des clubs (lecture seule)
# ---------------------------------------------------------------------------


def load_clubs(path: str | Path | None = None) -> dict[str, tuple[str, str]]:
    """Charge le référentiel CSV ``openfootball_name,club_name,country``.

    Retourne un dictionnaire ``nom openfootball -> (club_name, country)``.
    Lève ``ImporterError`` si le fichier est absent/illisible, si l'en-tête est
    invalide, si une ligne est incomplète ou si un nom est en double.
    """
    target = Path(path) if path is not None else DEFAULT_CLUBS_PATH
    if not target.exists():
        raise ImporterError(
            "Référentiel des clubs openfootball introuvable : "
            f"{target}. Créez importers/openfootball_clubs.csv "
            "(en-tête openfootball_name,club_name,country)."
        )
    try:
        with target.open("r", encoding="utf-8-sig", newline="") as handle:
            raw_rows = list(csv.reader(handle))
    except OSError:
        raise ImporterError(
            f"Référentiel des clubs openfootball illisible : {target}"
        ) from None

    header_index: dict[str, int] | None = None
    result: dict[str, tuple[str, str]] = {}
    for line_no, row in enumerate(raw_rows, start=1):
        if not row or all(not (cell or "").strip() for cell in row):
            continue
        cells = [(cell or "").strip() for cell in row]
        if header_index is None:
            lower = [cell.casefold() for cell in cells]
            open_idx = next(
                (idx for idx, name in enumerate(lower) if name in _OPENFOOTBALL_HEADER_ALIASES),
                None,
            )
            club_idx = next(
                (idx for idx, name in enumerate(lower) if name in _CLUB_HEADER_ALIASES),
                None,
            )
            country_idx = next(
                (idx for idx, name in enumerate(lower) if name in _COUNTRY_HEADER_ALIASES),
                None,
            )
            if open_idx is None or club_idx is None or country_idx is None:
                raise ImporterError(
                    f"En-tête invalide dans {target} : attendu "
                    "openfootball_name,club_name,country "
                    "(alias acceptés : name/source_name)."
                )
            header_index = {
                "open": open_idx,
                "club": club_idx,
                "country": country_idx,
            }
            continue

        # Tolère une ligne d'en-tête répétée.
        if all(cell.casefold() in {"openfootball_name", "source_name", "name", "club_name", "country"} for cell in cells):
            continue

        def cell_at(idx: int) -> str:
            return cells[idx] if idx < len(cells) else ""

        name = cell_at(header_index["open"])
        club_name = cell_at(header_index["club"])
        country = cell_at(header_index["country"])
        if not name or not club_name or not country:
            raise ImporterError(
                f"Ligne de club incomplète dans {target} (ligne {line_no}) : "
                "openfootball_name, club_name et country sont requis."
            )
        if name in result:
            raise ImporterError(
                f"Club openfootball en double dans {target} : {name!r}."
            )
        result[name] = (club_name, country)

    if header_index is None:
        raise ImporterError(
            f"Référentiel des clubs openfootball vide ou sans en-tête : {target}"
        )
    return result


# ---------------------------------------------------------------------------
# Conversion des fuseaux horaires vers UTC (ZoneInfo + repli stdlib complet)
# ---------------------------------------------------------------------------

_ZONE_CACHE: dict[str, Any] = {}


def _last_sunday(year: int, month: int) -> date:
    if month == 12:
        last = date(year, 12, 31)
    else:
        last = date(year, month + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() + 1) % 7)


def _get_zoneinfo(tz_name: str) -> Any:
    if tz_name not in _ZONE_CACHE:
        try:
            from zoneinfo import ZoneInfo

            _ZONE_CACHE[tz_name] = ZoneInfo(tz_name)
        except Exception:
            _ZONE_CACHE[tz_name] = None
    return _ZONE_CACHE[tz_name]


def _local_to_utc(local_dt: datetime, tz_name: str) -> datetime:
    """Convertit une heure locale naïve du fuseau du championnat en UTC aware."""
    tz = _get_zoneinfo(tz_name)
    if tz is not None:
        return local_dt.replace(tzinfo=tz).astimezone(timezone.utc)

    if tz_name == "Europe/London":
        # BST : dernier dimanche de mars 01:00 local -> dernier dimanche
        # d'octobre 02:00 local.
        start = datetime.combine(_last_sunday(local_dt.year, 3), dt_time(1, 0))
        end = datetime.combine(_last_sunday(local_dt.year, 10), dt_time(2, 0))
        if start <= local_dt < end:
            return (local_dt - timedelta(hours=1)).replace(tzinfo=timezone.utc)
        return local_dt.replace(tzinfo=timezone.utc)

    # Europe/Madrid, Europe/Berlin, Europe/Rome, Europe/Paris (CET/CEST) :
    # dernier dimanche de mars 02:00 local -> dernier dimanche d'octobre 03:00 local.
    start = datetime.combine(_last_sunday(local_dt.year, 3), dt_time(2, 0))
    end = datetime.combine(_last_sunday(local_dt.year, 10), dt_time(3, 0))
    offset_hours = 2 if start <= local_dt < end else 1
    return (local_dt - timedelta(hours=offset_hours)).replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Parsing des valeurs openfootball
# ---------------------------------------------------------------------------


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    match = _DATE_RE.fullmatch(value.strip())
    if not match:
        return None
    year, month, day = (int(part) for part in match.groups())
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _parse_time(value: Any) -> dt_time | None:
    if not isinstance(value, str):
        return None
    match = _TIME_RE.fullmatch(value.strip())
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        return None
    return dt_time(hour, minute)


def _parse_pair(value: Any) -> tuple[int, int] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    numbers: list[int] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int) or item < 0:
            return None
        numbers.append(item)
    return numbers[0], numbers[1]


def _parse_score(
    value: Any,
) -> tuple[tuple[int, int], tuple[int, int] | None] | None:
    """Valide un score openfootball ; retourne (ft, ht) ou None si invalide."""
    if isinstance(value, list):
        pair = _parse_pair(value)
        if pair is None or pair != (0, 0):
            return None
        return pair, None
    if isinstance(value, dict):
        ft = _parse_pair(value.get("ft"))
        if ft is None:
            return None
        ht: tuple[int, int] | None = None
        if "ht" in value and value.get("ht") is not None:
            ht = _parse_pair(value.get("ht"))
            if ht is None:
                return None
        return ft, ht
    return None


def _extract_matchday(round_name: Any, own_round: Any) -> int | None:
    if isinstance(own_round, str) and own_round.strip():
        candidate = own_round
    else:
        candidate = round_name
    if not isinstance(candidate, str):
        return None
    match = _MATCHDAY_RE.search(candidate)
    if not match:
        return None
    return int(match.group(1))


def _league_key_from_path(path: Path) -> str:
    name = path.name
    stem = name[:-5] if name.lower().endswith(".json") else path.stem
    if stem in LEAGUES:
        return stem
    lowered = stem.casefold()
    for key in LEAGUES:
        if lowered == key.casefold():
            return key
    for key in LEAGUES:
        prefix = key.casefold()
        if (
            lowered.startswith(prefix + "-")
            or lowered.startswith(prefix + "_")
            or lowered.startswith(prefix + ".")
        ):
            return key
    raise ImporterError(
        f"Championnat inconnu pour le fichier {name!r} : "
        f"ligues supportées : {', '.join(sorted(LEAGUES))}."
    )


# ---------------------------------------------------------------------------
# Conversion d'un fichier JSON openfootball
# ---------------------------------------------------------------------------


def _iter_match_entries(data: Any) -> list[tuple[Any, str | None]]:
    """Aplatit les formats openfootball en (match brut, nom de journée)."""
    entries: list[tuple[Any, str | None]] = []

    def add_rounds(rounds: list[Any]) -> None:
        for round_obj in rounds:
            if not isinstance(round_obj, dict):
                entries.append((None, None))
                continue
            round_name = round_obj.get("name")
            if not isinstance(round_name, str):
                other_round = round_obj.get("round")
                round_name = other_round if isinstance(other_round, str) else None
            matches = round_obj.get("matches")
            if isinstance(matches, list):
                for raw_match in matches:
                    entries.append((raw_match, round_name))

    if isinstance(data, dict):
        if isinstance(data.get("rounds"), list):
            add_rounds(data["rounds"])
        elif isinstance(data.get("matches"), list):
            for raw_match in data["matches"]:
                entries.append((raw_match, None))
        else:
            raise ImporterError(
                "Format JSON openfootball non reconnu : "
                "clé 'matches' ou 'rounds' attendue."
            )
    elif isinstance(data, list):
        if data and all(isinstance(item, dict) for item in data) and any(
            "matches" in item for item in data
        ):
            add_rounds(data)
        else:
            for raw_match in data:
                entries.append((raw_match, None))
    else:
        raise ImporterError(
            "Format JSON openfootball non reconnu : objet ou liste attendu."
        )
    return entries


def _club_input(name: str, clubs: dict[str, tuple[str, str]]) -> core.ClubInput:
    mapped = clubs.get(name)
    if mapped is not None:
        return core.ClubInput(provider_id=name, csv_name=mapped[0], country=mapped[1])
    return core.ClubInput(provider_id=name, csv_name=None, country=None)


def _convert_match(
    raw: Any,
    round_name: str | None,
    line: int,
    *,
    season: int,
    league_key: str,
    tz_name: str,
    clubs: dict[str, tuple[str, str]],
) -> tuple[core.MatchInput | None, str | None]:
    if not isinstance(raw, dict):
        return None, "match invalide"

    reasons: list[str] = []

    def add(reason: str) -> None:
        if reason not in reasons:
            reasons.append(reason)

    team1 = raw.get("team1")
    team2 = raw.get("team2")
    home_raw = team1.strip() if isinstance(team1, str) else ""
    away_raw = team2.strip() if isinstance(team2, str) else ""
    if not home_raw or not away_raw:
        add("équipe manquante")
    elif home_raw == away_raw:
        add("clubs identiques")

    parsed_date = _parse_date(raw.get("date"))
    if parsed_date is None:
        add("date invalide")
    elif not (date(season, 7, 1) <= parsed_date <= date(season + 1, 8, 31)):
        add("date hors saison")

    time_raw = raw.get("time")
    parsed_time: dt_time | None = None
    if time_raw is not None and time_raw != "":
        parsed_time = _parse_time(time_raw)
        if parsed_time is None:
            add("heure invalide")

    status_raw = raw.get("status")
    canceled = (
        isinstance(status_raw, str) and status_raw.strip().casefold() == "canceled"
    )

    score_raw = raw.get("score")
    score_present = score_raw is not None
    parsed_score = _parse_score(score_raw) if score_present else None
    if parsed_score is not None:
        ft, ht = parsed_score
        if ht is not None and (ht[0] > ft[0] or ht[1] > ft[1]):
            add("mi-temps supérieure au score final")

    status: str
    home_score: int | None = None
    away_score: int | None = None
    home_ht_score: int | None = None
    away_ht_score: int | None = None
    if canceled:
        if score_present and parsed_score is None:
            add("score invalide")
        status = "CANCELLED"
        home_score = away_score = home_ht_score = away_ht_score = None
    else:
        if not score_present:
            add("statut sans score")
        elif parsed_score is None:
            add("score invalide")
        status = "FINISHED"
        if parsed_score is not None:
            ft, ht = parsed_score
            home_score, away_score = ft
            if ht is not None:
                home_ht_score, away_ht_score = ht

    if reasons or parsed_date is None:
        return None, "; ".join(reasons) if reasons else "match invalide"

    if parsed_time is not None:
        local_dt = datetime.combine(parsed_date, parsed_time)
        kickoff_utc: datetime | None = _local_to_utc(local_dt, tz_name)
        match_date = kickoff_utc.date()
    else:
        kickoff_utc = None
        match_date = parsed_date

    provider_id = (
        f"{league_key}:{season}-{season + 1}:{home_raw}:{away_raw}"
    )
    matchday = _extract_matchday(round_name, raw.get("round"))

    return (
        core.MatchInput(
            line=line,
            provider_id=provider_id,
            match_date=match_date,
            kickoff_utc=kickoff_utc,
            status=status,
            home=_club_input(home_raw, clubs),
            away=_club_input(away_raw, clubs),
            home_score=home_score,
            away_score=away_score,
            home_ht_score=home_ht_score,
            away_ht_score=away_ht_score,
            matchday=matchday,
            warnings=[],
        ),
        None,
    )


def convert_file(
    path: str | Path,
    *,
    season: int,
    clubs: dict[str, tuple[str, str]] | None = None,
) -> core.NormalizedFile:
    """Lit un fichier JSON openfootball et le convertit en données normalisées."""
    target = Path(path)
    league_key = _league_key_from_path(target)
    code, tz_name = LEAGUES[league_key]
    if clubs is None:
        clubs = load_clubs()

    try:
        raw_bytes = target.read_bytes()
    except OSError as exc:
        raise ImporterError(
            f"Fichier JSON illisible : {target} "
            f"({exc.strerror or type(exc).__name__})"
        ) from None
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImporterError(
            f"Fichier JSON illisible : encodage UTF-8 invalide ({target.name})"
        ) from None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ImporterError(
            f"JSON invalide dans {target.name} : {exc.msg} "
            f"(ligne {exc.lineno}, colonne {exc.colno})"
        ) from None

    entries = _iter_match_entries(data)
    matches: list[core.MatchInput] = []
    rejected: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    for index, (raw_match, round_name) in enumerate(entries, start=1):
        match_input, reason = _convert_match(
            raw_match,
            round_name,
            index,
            season=season,
            league_key=league_key,
            tz_name=tz_name,
            clubs=clubs,
        )
        if match_input is None:
            rejected.append({"line": index, "reason": reason or "ligne invalide"})
        else:
            matches.append(match_input)

    reference = get_competition(code)
    competition = core.CompetitionInput(
        code=code,
        name=reference.name if reference is not None else None,
        country=reference.country if reference is not None else None,
    )
    season_input = core.SeasonInput(
        start_year=season, label=f"{season}/{season + 1}"
    )
    metadata = {
        "league": league_key,
        "competition_code": code,
        "timezone": tz_name,
        "season_key": f"{season}-{season + 1}",
    }
    return core.NormalizedFile(
        file_name=target.name,
        competition=competition,
        season=season_input,
        matches=matches,
        rejected=rejected,
        warnings=warnings,
        rows_read=len(entries),
        metadata=metadata,
    )


def run_import(
    *,
    season: int,
    files: Any,
    source_commit: str,
    apply: bool = False,
    allow_host: str | None = None,
    database_url: str | None = None,
    clubs_path: str | Path | None = None,
    out: Any = None,
    err: Any = None,
) -> int:
    """Charge le référentiel CSV une fois puis délègue l'import à ``core``."""
    if not isinstance(source_commit, str) or not source_commit.strip():
        raise ImporterError(
            "Commit source manquant : fournissez --source-commit (hash du commit)."
        )
    clubs = load_clubs(Path(clubs_path) if clubs_path is not None else None)

    def converter(path: Path, season_value: int) -> core.NormalizedFile:
        return convert_file(path, season=season_value, clubs=clubs)

    return core.run_import(
        season=season,
        files=files,
        converter=converter,
        provider=PROVIDER,
        source_commit=source_commit,
        apply=apply,
        allow_host=allow_host,
        database_url=database_url,
        out=out,
        err=err,
    )

