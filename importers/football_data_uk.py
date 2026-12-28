"""Importateur football-data.co.uk (fichiers CSV par saison) - ticket DB-02.

Aucune dépendance externe hors SQLAlchemy et bibliothèque standard.
Aucune cote n'est lue ni importée (seules les colonnes de ALLOWED_COLUMNS le
sont ; les autres sont seulement comptées dans le rapport).
Aucun appel réseau : la clé API et les cotes restent hors de ce module.
"""

from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime, time as dt_time, timedelta, timezone
from pathlib import Path
from typing import Any, Sequence, TextIO

from sqlalchemy import create_engine, event, inspect, or_, select
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import db
from competitions import get_competition

PROVIDER = "football-data.co.uk"

ALLOWED_COLUMNS = frozenset(
    {
        "Div",
        "Date",
        "Time",
        "HomeTeam",
        "AwayTeam",
        "FTHG",
        "FTAG",
        "FTR",
        "HTHG",
        "HTAG",
        "HTR",
        "Referee",
        "HS",
        "AS",
        "HST",
        "AST",
        "HF",
        "AF",
        "HC",
        "AC",
        "HY",
        "AY",
        "HR",
        "AR",
    }
)

DIV_TO_CODE = {"SP1": "PD", "E0": "PL", "D1": "BL1", "F1": "FL1", "I1": "SA"}

REQUIRED_TABLES = (
    "clubs",
    "club_competitions",
    "club_external_ids",
    "competitions",
    "seasons",
    "matches",
    "match_team_stats",
    "match_external_ids",
    "import_runs",
)

STAT_FIELDS = ("shots", "shots_on_target", "fouls", "corners", "yellow_cards", "red_cards")

_CANONICAL = {column.casefold(): column for column in ALLOWED_COLUMNS}
_SCORE_FIELDS = ("home_score", "away_score", "home_ht_score", "away_ht_score")
_DEFAULT_MAPPING_PATH = Path(__file__).resolve().parent / "club_mapping.csv"
_DEFAULT_CORRECTIONS_PATH = Path(__file__).resolve().parent / "corrections.csv"

_ISO_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?"
    r"(Z|z|[+-]\d{2}:?\d{2})$"
)


class ImporterError(Exception):
    """Erreur bloquante (configuration, schéma, fichier de référence)."""


class _RowError(Exception):
    """Rejet d'une ligne CSV avec motif stable."""


@dataclass
class _ParsedRow:
    line: int
    div: str
    code: str
    csv_date: date
    kickoff_utc: datetime | None
    match_date: date
    home_raw: str
    away_raw: str
    home_score: int | None
    away_score: int | None
    home_ht_score: int | None
    away_ht_score: int | None
    referee: str | None
    home_stats: dict[str, int | None]
    away_stats: dict[str, int | None]
    provider_id: str
    warnings: list[str]


# ---------------------------------------------------------------------------
# Validation de DATABASE_URL (jamais affichée en entier, jamais de mot de passe)
# ---------------------------------------------------------------------------


def validate_database_url(database_url: str, allow_host: str | None = None) -> str:
    """Valide DATABASE_URL : SQLite ou hôte autorisé uniquement.

    Retourne l'URL (éventuellement normalisée pour ``postgres://``). Les
    messages d'erreur ne contiennent jamais l'URL complète ni le mot de passe.
    """
    if not isinstance(database_url, str) or not database_url.strip():
        raise ImporterError(
            "DATABASE_URL est absente : définissez la variable d'environnement "
            "DATABASE_URL avant de lancer l'import."
        )
    raw = database_url.strip()
    candidate = raw
    lowered = raw.lower()
    if lowered.startswith("postgres://"):
        candidate = "postgresql://" + raw[len("postgres://") :]
    try:
        url = make_url(candidate)
        backend = url.get_backend_name()
    except Exception:
        raise ImporterError("DATABASE_URL est invalide ou illisible.") from None

    # Paramètres de détournement de connexion : refusés pour tout backend.
    forbidden = {"host", "hostaddr", "service"} & set((url.query or {}).keys())
    if forbidden:
        raise ImporterError(
            "DATABASE_URL refusée : paramètres d'URL non autorisés "
            f"({', '.join(sorted(forbidden))})."
        )

    if backend == "sqlite":
        return candidate
    host = (url.host or "").strip()
    if allow_host is None:
        if host.lower() not in {"localhost", "127.0.0.1"}:
            raise ImporterError(
                "Base de données refusée (hôte : "
                f"{url.host or 'aucun'}, base : {url.database or 'aucune'}) : "
                "seuls SQLite et les hôtes localhost / 127.0.0.1 sont autorisés."
            )
    else:
        allowed = allow_host.strip().lower()
        if host.lower() != allowed:
            raise ImporterError(
                "Base de données refusée (hôte non autorisé) : "
                f"l'hôte de l'URL doit être exactement {allowed}."
            )
        if "-pooler" in host.lower():
            raise ImporterError(
                "Base de données refusée : l'hôte ne doit pas contenir '-pooler'."
            )
        sslmode = (url.query.get("sslmode") or "").strip().lower()
        if sslmode not in {"require", "verify-ca", "verify-full"}:
            raise ImporterError(
                "Base de données refusée : sslmode doit être require, "
                "verify-ca ou verify-full pour un hôte distant."
            )
    return db._normalize_database_url(candidate)


def describe_database_target(database_url: str) -> str:
    """Décrit la cible sans jamais exposer identifiants ni mot de passe."""
    try:
        url = make_url(database_url)
    except Exception:
        return "base de données (cible illisible)"
    backend = url.get_backend_name()
    if backend == "sqlite":
        database = url.database or ":memory:"
        return f"SQLite (hôte local, base : {database})"
    return f"{backend} (hôte : {url.host or 'aucun'}, base : {url.database or 'aucune'})"


def _sanitize_error(exc: BaseException, database_url: str) -> str:
    text = f"{type(exc).__name__}: {exc}"
    if database_url:
        text = text.replace(database_url, "***")
    try:
        password = make_url(database_url).password
    except Exception:
        password = None
    if password:
        text = text.replace(str(password), "***")
    text = re.sub(r"://[^/@\s]+@", "://***@", text)
    if len(text) > 400:
        text = text[:400] + "..."
    return f"erreur pendant l'import : {text}"


# ---------------------------------------------------------------------------
# Fuseau Europe/London -> UTC (ZoneInfo si tzdata, sinon règles UK stdlib)
# ---------------------------------------------------------------------------

_LONDON_TZ_READY = False
_LONDON_TZ: Any = None


def _last_sunday(year: int, month: int) -> date:
    if month == 12:
        last = date(year, 12, 31)
    else:
        last = date(year, month + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() + 1) % 7)


def _get_london_tz() -> Any:
    global _LONDON_TZ_READY, _LONDON_TZ
    if not _LONDON_TZ_READY:
        try:
            from zoneinfo import ZoneInfo

            _LONDON_TZ = ZoneInfo("Europe/London")
        except Exception:
            _LONDON_TZ = None
        _LONDON_TZ_READY = True
    return _LONDON_TZ


def _london_local_to_utc(local_dt: datetime) -> datetime:
    """Convertit une heure locale Europe/London (naïve) en datetime UTC aware."""
    tz = _get_london_tz()
    if tz is not None:
        return local_dt.replace(tzinfo=tz).astimezone(timezone.utc)
    # Repli stdlib sans tzdata : BST du dernier dimanche de mars 01:00 UTC
    # au dernier dimanche d'octobre 01:00 UTC (heure locale 02:00 -> 01:00).
    start_local = datetime.combine(_last_sunday(local_dt.year, 3), dt_time(1, 0))
    end_local = datetime.combine(_last_sunday(local_dt.year, 10), dt_time(2, 0))
    if start_local <= local_dt < end_local:
        return (local_dt - timedelta(hours=1)).replace(tzinfo=timezone.utc)
    return local_dt.replace(tzinfo=timezone.utc)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _fmt(value: Any) -> str:
    if isinstance(value, datetime):
        return _as_utc(value).isoformat().replace("+00:00", "Z")
    return str(value)


# ---------------------------------------------------------------------------
# Parsing des valeurs
# ---------------------------------------------------------------------------


def _parse_date_strict(raw: str) -> date | None:
    match = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", raw)
    if not match:
        return None
    day, month, year = (int(part) for part in match.groups())
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _parse_time_strict(raw: str) -> dt_time | None:
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", raw)
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        return None
    return dt_time(hour, minute)


def _parse_iso_utc(raw: str) -> datetime | None:
    value = raw.strip()
    if not value or not _ISO_RE.fullmatch(value):
        return None
    normalized = value
    if normalized.endswith(("Z", "z")):
        normalized = normalized[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


# ---------------------------------------------------------------------------
# Fichiers de référence (mapping clubs en lecture seule, corrections)
# ---------------------------------------------------------------------------


def _load_club_mapping(path: Path | None = None) -> dict[tuple[str, str], list[tuple[str, str]]]:
    target = Path(path) if path is not None else _DEFAULT_MAPPING_PATH
    try:
        with target.open("r", encoding="utf-8-sig", newline="") as handle:
            raw_rows = list(csv.reader(handle))
    except OSError:
        raise ImporterError(f"Mapping des clubs illisible : {target}") from None
    index: dict[tuple[str, str], list[tuple[str, str]]] = {}
    header_checked = False
    for row in raw_rows:
        if not row or all(not (cell or "").strip() for cell in row):
            continue
        cells = [(cell or "").strip() for cell in row]
        if not header_checked:
            header_checked = True
            if cells and cells[0].lower() == "div":
                continue
        if len(cells) < 4:
            continue
        div, source_name, club_name, country = cells[0], cells[1], cells[2], cells[3]
        if not div or not source_name:
            continue
        index.setdefault((div, source_name), []).append((club_name, country))
    return index


def _load_corrections(path: Path | None = None) -> dict[str, dict[str, datetime]]:
    target = Path(path) if path is not None else _DEFAULT_CORRECTIONS_PATH
    result: dict[str, dict[str, datetime]] = {}
    if not target.exists():
        return result
    try:
        text = target.read_text(encoding="utf-8-sig")
    except OSError:
        raise ImporterError(f"Fichier de corrections illisible : {target}") from None
    for row in csv.reader(io.StringIO(text)):
        if not row or all(not (cell or "").strip() for cell in row):
            continue
        cells = [(cell or "").strip() for cell in row]
        if cells[0] == "provider_id":
            continue
        if len(cells) < 3 or not cells[0] or not cells[1]:
            raise ImporterError(
                "Ligne de correction invalide : attendu provider_id,field,value,reason."
            )
        provider_id, field, value = cells[0], cells[1], cells[2]
        if field != "kickoff_utc":
            raise ImporterError(
                f"Champ de correction non supporté pour {provider_id} : {field!r} "
                "(seul kickoff_utc est accepté)."
            )
        parsed = _parse_iso_utc(value)
        if parsed is None:
            raise ImporterError(
                f"Valeur de correction invalide pour {provider_id} : {value!r} "
                "(attendu ISO 8601 UTC avec Z ou offset)."
            )
        result.setdefault(provider_id, {})[field] = parsed
    return result


# ---------------------------------------------------------------------------
# Lecture CSV, en-têtes, colonnes ignorées
# ---------------------------------------------------------------------------


def _parse_csv_text(text: str) -> tuple[list[tuple[int, dict[str, str]]], int]:
    reader = csv.reader(io.StringIO(text))
    header: list[str] | None = None
    records: list[tuple[int, list[str]]] = []
    for row in reader:
        if not row or all(not (cell or "").strip() for cell in row):
            continue
        if header is None:
            header = row
            continue
        records.append((reader.line_num, row))
    if header is None:
        return [], 0
    canonical_idx: dict[str, int] = {}
    ignored_names: list[str] = []
    for idx, cell in enumerate(header):
        name = (cell or "").strip()
        if not name:
            continue
        canonical = _CANONICAL.get(name.casefold())
        if canonical is not None:
            canonical_idx.setdefault(canonical, idx)
        else:
            ignored_names.append(name)
    rows: list[tuple[int, dict[str, str]]] = []
    for line_no, row in records:
        values: dict[str, str] = {}
        for canonical, idx in canonical_idx.items():
            values[canonical] = (row[idx] or "").strip() if idx < len(row) else ""
        rows.append((line_no, values))
    return rows, len(set(ignored_names))


def _make_provider_id(values: dict[str, str], label: str) -> str:
    return (
        f"{values.get('Div', '').strip()}:{label}:"
        f"{values.get('HomeTeam', '').strip()}:{values.get('AwayTeam', '').strip()}"
    )


# ---------------------------------------------------------------------------
# Validation d'une ligne
# ---------------------------------------------------------------------------


def _validate_scalar(
    values: dict[str, str],
    line_no: int,
    season: int,
    label: str,
    is_duplicate: bool,
) -> tuple[_ParsedRow | None, list[str]]:
    reasons: list[str] = []

    def add(reason: str) -> None:
        if reason not in reasons:
            reasons.append(reason)

    warnings: list[str] = []

    div = values.get("Div", "").strip()
    code = DIV_TO_CODE.get(div)
    if not div or code is None or get_competition(code) is None:
        add("division inconnue")

    date_raw = values.get("Date", "").strip()
    csv_date = _parse_date_strict(date_raw) if date_raw else None
    if csv_date is None:
        add("date invalide")
    elif not (date(season, 7, 1) <= csv_date <= date(season + 1, 6, 30)):
        add("date hors saison")

    time_raw = values.get("Time", "").strip()
    parsed_time: dt_time | None = None
    if time_raw:
        parsed_time = _parse_time_strict(time_raw)
        if parsed_time is None:
            add("heure invalide")

    home_raw = values.get("HomeTeam", "").strip()
    away_raw = values.get("AwayTeam", "").strip()
    if home_raw and away_raw and home_raw == away_raw:
        add("clubs identiques")

    def int_value(column: str, reason: str) -> int | None:
        raw = values.get(column, "").strip()
        if raw == "":
            return None
        if re.fullmatch(r"[0-9]+", raw):
            return int(raw)
        add(reason)
        return None

    fthg = int_value("FTHG", "score invalide")
    ftag = int_value("FTAG", "score invalide")
    hthg = int_value("HTHG", "score invalide")
    htag = int_value("HTAG", "score invalide")

    hs = int_value("HS", "statistique invalide")
    hst = int_value("HST", "statistique invalide")
    hf = int_value("HF", "statistique invalide")
    hc = int_value("HC", "statistique invalide")
    hy = int_value("HY", "statistique invalide")
    hr = int_value("HR", "statistique invalide")
    as_ = int_value("AS", "statistique invalide")
    ast = int_value("AST", "statistique invalide")
    af = int_value("AF", "statistique invalide")
    ac = int_value("AC", "statistique invalide")
    ay = int_value("AY", "statistique invalide")
    ar = int_value("AR", "statistique invalide")

    if hthg is not None and fthg is not None and hthg > fthg:
        add("mi-temps supérieure au score final")
    if htag is not None and ftag is not None and htag > ftag:
        add("mi-temps supérieure au score final")

    ftr = values.get("FTR", "").strip()
    if ftr:
        if ftr not in {"H", "D", "A"}:
            add("FTR invalide")
        elif fthg is not None and ftag is not None:
            expected = "H" if fthg > ftag else ("D" if fthg == ftag else "A")
            if ftr != expected:
                add("FTR incohérent")

    htr = values.get("HTR", "").strip()
    if htr:
        if htr not in {"H", "D", "A"}:
            add("HTR invalide")
        elif hthg is not None and htag is not None:
            expected_ht = "H" if hthg > htag else ("D" if hthg == htag else "A")
            if htr != expected_ht:
                add("HTR incohérent")

    if is_duplicate:
        add("affiche en double")

    if parsed_time is not None:
        minutes = parsed_time.hour * 60 + parsed_time.minute
        if minutes < 11 * 60 or minutes > 21 * 60:
            warnings.append("heure hors plage autorisée")
    if hst is not None and hs is not None and hst > hs:
        warnings.append("tirs cadrés supérieurs aux tirs")
    if ast is not None and as_ is not None and ast > as_:
        warnings.append("tirs cadrés supérieurs aux tirs")

    if reasons:
        return None, reasons

    kickoff_utc: datetime | None = None
    if csv_date is not None and parsed_time is not None:
        kickoff_utc = _london_local_to_utc(datetime.combine(csv_date, parsed_time))
    match_date = kickoff_utc.date() if kickoff_utc is not None else csv_date
    assert csv_date is not None and code is not None and match_date is not None

    referee = values.get("Referee", "").strip() or None
    parsed = _ParsedRow(
        line=line_no,
        div=div,
        code=code,
        csv_date=csv_date,
        kickoff_utc=kickoff_utc,
        match_date=match_date,
        home_raw=home_raw,
        away_raw=away_raw,
        home_score=fthg,
        away_score=ftag,
        home_ht_score=hthg,
        away_ht_score=htag,
        referee=referee,
        home_stats={
            "shots": hs,
            "shots_on_target": hst,
            "fouls": hf,
            "corners": hc,
            "yellow_cards": hy,
            "red_cards": hr,
        },
        away_stats={
            "shots": as_,
            "shots_on_target": ast,
            "fouls": af,
            "corners": ac,
            "yellow_cards": ay,
            "red_cards": ar,
        },
        provider_id=_make_provider_id(values, label),
        warnings=warnings,
    )
    return parsed, []


# ---------------------------------------------------------------------------
# Résolution clubs / compétition / saison
# ---------------------------------------------------------------------------


def _resolve_club(
    session: Session,
    div_raw: str,
    source_name: str,
    mapping_index: dict[tuple[str, str], list[tuple[str, str]]],
    cache: dict[tuple[str, str], int],
) -> db.Club:
    if not source_name:
        raise _RowError("club introuvable dans le mapping")
    key = (div_raw, source_name)
    if key in cache:
        cached = session.get(db.Club, cache[key])
        if cached is not None:
            return cached

    external = session.scalars(
        select(db.ClubExternalId).where(
            db.ClubExternalId.provider == PROVIDER,
            db.ClubExternalId.provider_id == source_name,
        )
    ).first()
    if external is not None:
        club = session.get(db.Club, external.club_id)
        if club is not None:
            cache[key] = club.id
            return club

    entries = mapping_index.get(key, [])
    if not entries:
        raise _RowError("club introuvable dans le mapping")
    if len(entries) > 1:
        raise _RowError("club ambigu")
    club_name, country = entries[0]

    found = session.scalars(
        select(db.Club).where(db.Club.name == club_name, db.Club.country == country)
    ).all()
    if len(found) > 1:
        raise _RowError("club ambigu")
    if found:
        club = found[0]
    else:
        club = db.Club(
            name=club_name,
            country=country,
            data_complete=False,
            source=PROVIDER,
            extra={},
            locked_fields=[],
        )
        session.add(club)
        session.flush()

    existing_pid = session.scalars(
        select(db.ClubExternalId).where(
            db.ClubExternalId.provider == PROVIDER,
            db.ClubExternalId.provider_id == source_name,
        )
    ).first()
    if existing_pid is None:
        existing_club_provider = session.scalars(
            select(db.ClubExternalId).where(
                db.ClubExternalId.club_id == club.id,
                db.ClubExternalId.provider == PROVIDER,
            )
        ).first()
        if existing_club_provider is None:
            session.add(
                db.ClubExternalId(
                    club_id=club.id, provider=PROVIDER, provider_id=source_name
                )
            )
            session.flush()
    cache[key] = club.id
    return club


def _get_or_create_season(
    session: Session, code: str, season: int, label: str
) -> db.Season:
    competition = session.scalars(
        select(db.Competition).where(db.Competition.code == code)
    ).first()
    if competition is None:
        reference = get_competition(code)
        if reference is None:
            raise _RowError("division inconnue")
        competition = db.Competition(
            code=code,
            name=reference.name,
            country=reference.country,
            source=PROVIDER,
            extra={},
            locked_fields=[],
        )
        session.add(competition)
        session.flush()
    season_obj = session.scalars(
        select(db.Season).where(
            db.Season.competition_id == competition.id,
            db.Season.start_year == season,
        )
    ).first()
    if season_obj is None:
        season_obj = db.Season(
            competition_id=competition.id,
            start_year=season,
            label=f"{season}/{season + 1}",
            source=PROVIDER,
            extra={},
            locked_fields=[],
        )
        session.add(season_obj)
        session.flush()
    return season_obj


def _ensure_club_competition(
    session: Session, club_id: int, code: str, cache: set[tuple[int, str]]
) -> None:
    key = (club_id, code)
    if key in cache:
        return
    existing = session.scalars(
        select(db.ClubCompetition).where(
            db.ClubCompetition.club_id == club_id,
            db.ClubCompetition.competition_code == code,
        )
    ).first()
    if existing is None:
        session.add(
            db.ClubCompetition(club_id=club_id, competition_code=code)
        )
        session.flush()
    cache.add(key)


# ---------------------------------------------------------------------------
# Résolution de la cible (match externe / match manuel / nouveau match)
# ---------------------------------------------------------------------------


def _existing_utc_date(match: db.Match) -> date:
    if match.kickoff_utc is not None:
        return _as_utc(match.kickoff_utc).date()
    return match.match_date


def _resolve_target(
    session: Session,
    season_id: int,
    home_id: int,
    away_id: int,
    provider_id: str,
    eff_date: date,
) -> tuple[db.Match | None, str]:
    external = session.scalars(
        select(db.MatchExternalId).where(
            db.MatchExternalId.provider == PROVIDER,
            db.MatchExternalId.provider_id == provider_id,
        )
    ).first()
    if external is not None:
        match = session.get(db.Match, external.match_id)
        if match is not None:
            return match, "update"

    candidates = list(
        session.scalars(
            select(db.Match).where(
                db.Match.season_id == season_id,
                db.Match.home_club_id == home_id,
                db.Match.away_club_id == away_id,
            )
        ).all()
    )
    if candidates:
        ids = [match.id for match in candidates]
        blocked = set(
            session.scalars(
                select(db.MatchExternalId.match_id).where(
                    db.MatchExternalId.provider == PROVIDER,
                    db.MatchExternalId.match_id.in_(ids),
                )
            ).all()
        )
        candidates = [match for match in candidates if match.id not in blocked]
    if len(candidates) > 1:
        raise _RowError("match existant ambigu")
    if len(candidates) == 1:
        existing = candidates[0]
        if _existing_utc_date(existing) != eff_date:
            raise _RowError("date différente du match existant")
        return existing, "attach"
    return None, "new"


def _compute_final_date(
    target: db.Match | None,
    mode: str,
    eff_kickoff: datetime | None,
    eff_date: date,
    correction: datetime | None,
) -> date:
    if correction is not None:
        return correction.date()
    if target is None:
        return eff_date
    locks = set(target.locked_fields or [])
    if "match_date" in locks:
        return target.match_date
    stored_kickoff = _as_utc(target.kickoff_utc) if target.kickoff_utc is not None else None
    if "kickoff_utc" in locks:
        return stored_kickoff.date() if stored_kickoff is not None else target.match_date
    if eff_kickoff is not None:
        return _as_utc(eff_kickoff).date()
    if stored_kickoff is not None:
        return stored_kickoff.date()
    return eff_date


def _has_day_conflict(
    session: Session,
    season_id: int,
    home_id: int,
    away_id: int,
    final_date: date,
    target_id: int | None,
) -> bool:
    ids = list(
        session.scalars(
            select(db.Match.id).where(
                db.Match.season_id == season_id,
                db.Match.match_date == final_date,
                or_(
                    db.Match.home_club_id == home_id,
                    db.Match.away_club_id == home_id,
                    db.Match.home_club_id == away_id,
                    db.Match.away_club_id == away_id,
                ),
            )
        ).all()
    )
    for match_id in ids:
        if target_id is not None and match_id == target_id:
            continue
        return True
    return False


# ---------------------------------------------------------------------------
# Application : création, rattachement, mise à jour, statistiques
# ---------------------------------------------------------------------------


def _apply_correction(match: db.Match, corrected: datetime) -> bool:
    changed = False
    corrected = _as_utc(corrected)
    current = _as_utc(match.kickoff_utc) if match.kickoff_utc is not None else None
    if current != corrected:
        match.kickoff_utc = corrected
        changed = True
    if match.match_date != corrected.date():
        match.match_date = corrected.date()
        changed = True
    locks = list(match.locked_fields or [])
    if "kickoff_utc" not in locks:
        locks.append("kickoff_utc")
        match.locked_fields = locks
        changed = True
    return changed


def _apply_new(
    session: Session,
    season_id: int,
    home_id: int,
    away_id: int,
    parsed: _ParsedRow,
    eff_kickoff: datetime | None,
    eff_date: date,
    correction: datetime | None,
) -> db.Match:
    extra = {"referee": parsed.referee} if parsed.referee else {}
    locks = ["kickoff_utc"] if correction is not None else []
    match = db.Match(
        season_id=season_id,
        home_club_id=home_id,
        away_club_id=away_id,
        match_date=eff_date,
        kickoff_utc=_as_utc(eff_kickoff) if eff_kickoff is not None else None,
        status="FINISHED",
        home_score=parsed.home_score,
        away_score=parsed.away_score,
        home_ht_score=parsed.home_ht_score,
        away_ht_score=parsed.away_ht_score,
        source=PROVIDER,
        extra=extra,
        locked_fields=locks,
    )
    session.add(match)
    session.flush()
    session.add(
        db.MatchExternalId(
            match_id=match.id, provider=PROVIDER, provider_id=parsed.provider_id
        )
    )
    session.add(
        db.MatchTeamStats(
            match_id=match.id,
            club_id=home_id,
            source=PROVIDER,
            extra={},
            locked_fields=[],
            **parsed.home_stats,
        )
    )
    session.add(
        db.MatchTeamStats(
            match_id=match.id,
            club_id=away_id,
            source=PROVIDER,
            extra={},
            locked_fields=[],
            **parsed.away_stats,
        )
    )
    return match


def _sync_stats(
    session: Session,
    match: db.Match,
    club_id: int,
    incoming: dict[str, int | None],
    *,
    attach: bool,
    label: str,
    line_no: int,
    discrepancies: list[dict[str, Any]],
    warn_list: list[str],
) -> bool:
    stats = session.scalars(
        select(db.MatchTeamStats).where(
            db.MatchTeamStats.match_id == match.id,
            db.MatchTeamStats.club_id == club_id,
        )
    ).first()
    if stats is None:
        stats = db.MatchTeamStats(
            match_id=match.id,
            club_id=club_id,
            source=PROVIDER,
            extra={},
            locked_fields=[],
            **incoming,
        )
        session.add(stats)
        return True
    locked = set(stats.locked_fields or [])
    changed = False
    for field in STAT_FIELDS:
        value = incoming.get(field)
        if value is None:
            continue
        current = getattr(stats, field)
        if field in locked:
            if attach and current is not None and current != value:
                msg = (
                    "écart avec les statistiques existantes "
                    f"({label}.{field} : existant={_fmt(current)}, csv={_fmt(value)})"
                )
                warn_list.append(msg)
                discrepancies.append(
                    {
                        "line": line_no,
                        "field": f"{label}.{field}",
                        "existing": _fmt(current),
                        "incoming": _fmt(value),
                    }
                )
            continue
        if attach:
            if current is None:
                setattr(stats, field, value)
                changed = True
            elif current != value:
                msg = (
                    "écart avec les statistiques existantes "
                    f"({label}.{field} : existant={_fmt(current)}, csv={_fmt(value)})"
                )
                warn_list.append(msg)
                discrepancies.append(
                    {
                        "line": line_no,
                        "field": f"{label}.{field}",
                        "existing": _fmt(current),
                        "incoming": _fmt(value),
                    }
                )
        else:
            if current != value:
                setattr(stats, field, value)
                changed = True
    return changed


def _apply_attach(
    session: Session,
    match: db.Match,
    home: db.Club,
    away: db.Club,
    parsed: _ParsedRow,
    eff_kickoff: datetime | None,
    eff_date: date,
    correction: datetime | None,
    line_no: int,
    discrepancies: list[dict[str, Any]],
) -> list[str]:
    session.add(
        db.MatchExternalId(
            match_id=match.id, provider=PROVIDER, provider_id=parsed.provider_id
        )
    )
    warn_list: list[str] = []

    def discrepancy(field: str, existing: Any, incoming: Any) -> None:
        warn_list.append(
            f"écart avec le match existant : {field} "
            f"(existant={_fmt(existing)}, csv={_fmt(incoming)})"
        )
        discrepancies.append(
            {
                "line": line_no,
                "field": field,
                "existing": _fmt(existing),
                "incoming": _fmt(incoming),
            }
        )

    if correction is not None:
        _apply_correction(match, correction)

    locks = set(match.locked_fields or [])
    incoming_kickoff = _as_utc(eff_kickoff) if eff_kickoff is not None else None
    stored_kickoff = _as_utc(match.kickoff_utc) if match.kickoff_utc is not None else None
    if incoming_kickoff is not None:
        if "kickoff_utc" in locks:
            if stored_kickoff is not None and stored_kickoff != incoming_kickoff:
                discrepancy("kickoff_utc", stored_kickoff, incoming_kickoff)
        elif stored_kickoff is None:
            match.kickoff_utc = incoming_kickoff
            if "match_date" not in locks and match.match_date != incoming_kickoff.date():
                match.match_date = incoming_kickoff.date()
        elif stored_kickoff != incoming_kickoff:
            discrepancy("kickoff_utc", stored_kickoff, incoming_kickoff)

    if "status" in locks:
        if match.status and match.status != "FINISHED":
            discrepancy("status", match.status, "FINISHED")
    else:
        if not match.status:
            match.status = "FINISHED"
        elif match.status != "FINISHED":
            discrepancy("status", match.status, "FINISHED")

    for field in _SCORE_FIELDS:
        value = getattr(parsed, field)
        if value is None:
            continue
        current = getattr(match, field)
        if field in locks:
            if current is not None and current != value:
                discrepancy(field, current, value)
            continue
        if current is None:
            setattr(match, field, value)
        elif current != value:
            discrepancy(field, current, value)

    if parsed.referee:
        extra = dict(match.extra or {})
        current_referee = extra.get("referee")
        if "extra" in locks or "referee" in locks:
            if current_referee not in (None, "") and current_referee != parsed.referee:
                discrepancy("referee", current_referee, parsed.referee)
        elif current_referee in (None, ""):
            extra["referee"] = parsed.referee
            match.extra = extra
        elif current_referee != parsed.referee:
            discrepancy("referee", current_referee, parsed.referee)

    if not match.source and "source" not in locks:
        match.source = PROVIDER

    _sync_stats(
        session,
        match,
        home.id,
        parsed.home_stats,
        attach=True,
        label="domicile",
        line_no=line_no,
        discrepancies=discrepancies,
        warn_list=warn_list,
    )
    _sync_stats(
        session,
        match,
        away.id,
        parsed.away_stats,
        attach=True,
        label="extérieur",
        line_no=line_no,
        discrepancies=discrepancies,
        warn_list=warn_list,
    )
    return warn_list


def _apply_update(
    session: Session,
    match: db.Match,
    home: db.Club,
    away: db.Club,
    parsed: _ParsedRow,
    eff_kickoff: datetime | None,
    eff_date: date,
    correction: datetime | None,
    line_no: int,
    discrepancies: list[dict[str, Any]],
) -> tuple[bool, list[str]]:
    changed = False
    warn_list: list[str] = []

    if correction is not None:
        if _apply_correction(match, correction):
            changed = True

    locks = set(match.locked_fields or [])

    if "kickoff_utc" not in locks and eff_kickoff is not None:
        incoming_kickoff = _as_utc(eff_kickoff)
        stored = _as_utc(match.kickoff_utc) if match.kickoff_utc is not None else None
        if stored != incoming_kickoff:
            match.kickoff_utc = incoming_kickoff
            changed = True

    if correction is None and "match_date" not in locks:
        if match.kickoff_utc is not None:
            desired_date = _as_utc(match.kickoff_utc).date()
        else:
            desired_date = eff_date
        if match.match_date != desired_date:
            match.match_date = desired_date
            changed = True

    if "status" not in locks and match.status != "FINISHED":
        match.status = "FINISHED"
        changed = True

    for field in _SCORE_FIELDS:
        value = getattr(parsed, field)
        if value is None or field in locks:
            continue
        if getattr(match, field) != value:
            setattr(match, field, value)
            changed = True

    if parsed.referee and "extra" not in locks and "referee" not in locks:
        extra = dict(match.extra or {})
        if extra.get("referee") != parsed.referee:
            extra["referee"] = parsed.referee
            match.extra = extra
            changed = True

    if match.source is None and "source" not in locks:
        match.source = PROVIDER
        changed = True

    for club, stats, label in (
        (home, parsed.home_stats, "domicile"),
        (away, parsed.away_stats, "extérieur"),
    ):
        if _sync_stats(
            session,
            match,
            club.id,
            stats,
            attach=False,
            label=label,
            line_no=line_no,
            discrepancies=discrepancies,
            warn_list=warn_list,
        ):
            changed = True

    return changed, warn_list


# ---------------------------------------------------------------------------
# Traitement d'un fichier
# ---------------------------------------------------------------------------


def _process_records(
    session: Session,
    *,
    out: TextIO,
    season: int,
    label: str,
    rows: list[tuple[int, dict[str, str]]],
    duplicates: list[bool],
    mapping_index: dict[tuple[str, str], list[tuple[str, str]]],
    corrections: dict[str, dict[str, datetime]],
) -> dict[str, Any]:
    rejected: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    discrepancies: list[dict[str, Any]] = []
    created = updated = unchanged = accepted = 0
    club_cache: dict[tuple[str, str], int] = {}
    competition_cache: set[tuple[int, str]] = set()

    for (line_no, values), is_duplicate in zip(rows, duplicates):
        parsed, reasons = _validate_scalar(
            values, line_no, season, label, is_duplicate
        )
        if parsed is None:
            rejected.append({"line": line_no, "reason": "; ".join(reasons)})
            continue

        try:
            home = _resolve_club(
                session, parsed.div, parsed.home_raw, mapping_index, club_cache
            )
            away = _resolve_club(
                session, parsed.div, parsed.away_raw, mapping_index, club_cache
            )
        except _RowError as exc:
            rejected.append({"line": line_no, "reason": str(exc)})
            continue

        if home.id == away.id:
            rejected.append({"line": line_no, "reason": "clubs identiques"})
            continue

        try:
            season_obj = _get_or_create_season(session, parsed.code, season, label)
        except _RowError as exc:
            rejected.append({"line": line_no, "reason": str(exc)})
            continue

        _ensure_club_competition(
            session, home.id, parsed.code, competition_cache
        )
        _ensure_club_competition(
            session, away.id, parsed.code, competition_cache
        )

        pid = parsed.provider_id
        correction = corrections.get(pid, {}).get("kickoff_utc")
        eff_kickoff = correction if correction is not None else parsed.kickoff_utc
        eff_date = correction.date() if correction is not None else parsed.match_date

        try:
            target, mode = _resolve_target(
                session, season_obj.id, home.id, away.id, pid, eff_date
            )
        except _RowError as exc:
            rejected.append({"line": line_no, "reason": str(exc)})
            continue

        final_date = _compute_final_date(
            target, mode, eff_kickoff, eff_date, correction
        )
        if _has_day_conflict(
            session,
            season_obj.id,
            home.id,
            away.id,
            final_date,
            target.id if target is not None else None,
        ):
            rejected.append(
                {"line": line_no, "reason": "club jouant deux fois le même jour"}
            )
            continue

        line_warnings = [
            {"line": line_no, "reason": reason} for reason in parsed.warnings
        ]
        if mode == "new":
            _apply_new(
                session,
                season_obj.id,
                home.id,
                away.id,
                parsed,
                eff_kickoff,
                eff_date,
                correction,
            )
            created += 1
            warnings.extend(line_warnings)
        elif mode == "attach":
            assert target is not None
            disc_warnings = _apply_attach(
                session,
                target,
                home,
                away,
                parsed,
                eff_kickoff,
                eff_date,
                correction,
                line_no,
                discrepancies,
            )
            updated += 1
            warnings.extend(line_warnings)
            warnings.extend(
                {"line": line_no, "reason": reason} for reason in disc_warnings
            )
        else:
            assert target is not None
            changed, disc_warnings = _apply_update(
                session,
                target,
                home,
                away,
                parsed,
                eff_kickoff,
                eff_date,
                correction,
                line_no,
                discrepancies,
            )
            if changed:
                updated += 1
            else:
                unchanged += 1
            warnings.extend(line_warnings)
            warnings.extend(
                {"line": line_no, "reason": reason} for reason in disc_warnings
            )

        session.flush()
        accepted += 1
        if accepted % 100 == 0:
            print(f"Progression : {accepted} matchs acceptés", file=out)

    return {
        "rejected": rejected,
        "warnings": warnings,
        "discrepancies": discrepancies,
        "rows_accepted": accepted,
        "rows_rejected": len(rejected),
        "created": created,
        "updated": updated,
        "unchanged": unchanged,
    }


def _record_import_run(
    engine: Engine,
    *,
    file_name: str,
    sha256: str,
    status: str,
    started_at: datetime,
    rows_total: int,
    rows_accepted: int,
    rows_rejected: int,
    report: dict[str, Any],
    database_url: str,
    err: TextIO,
) -> None:
    session = Session(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        session.add(
            db.ImportRun(
                provider=PROVIDER,
                file_name=file_name,
                file_sha256=sha256,
                status=status,
                started_at=started_at,
                finished_at=datetime.now(timezone.utc),
                rows_total=rows_total,
                rows_accepted=rows_accepted,
                rows_rejected=rows_rejected,
                report=report,
            )
        )
        session.commit()
    except Exception as exc:
        try:
            session.rollback()
        except Exception:
            pass
        print(
            "Avertissement : impossible d'enregistrer le rapport d'import "
            f"(import_runs) pour {file_name} : {_sanitize_error(exc, database_url)}",
            file=err,
        )
    finally:
        session.close()


def _print_report(report: dict[str, Any], out: TextIO, err: TextIO) -> None:
    print(f"Fichier : {report['file']}", file=out)
    print(f"  Statut : {report['status']}", file=out)
    if report.get("sha256"):
        print(f"  SHA256 : {report['sha256']}", file=out)
    print(
        "  Lignes lues : "
        f"{report['rows_read']} | acceptées : {report['rows_accepted']} "
        f"| rejetées : {report['rows_rejected']}",
        file=out,
    )
    print(
        "  Matchs : "
        f"créés={report['created']}, mis à jour={report['updated']}, "
        f"inchangés={report['unchanged']}",
        file=out,
    )
    if report["rejected"]:
        print("  Lignes rejetées :", file=out)
        for item in report["rejected"]:
            print(f"    - ligne {item['line']} : {item['reason']}", file=out)
    if report["warnings"]:
        print("  Avertissements :", file=out)
        for item in report["warnings"]:
            print(f"    - ligne {item['line']} : {item['reason']}", file=out)
    if report["ignored_columns"]:
        print(f"  Colonnes ignorées : {report['ignored_columns']}", file=out)
    if report.get("error"):
        print(f"  Erreur : {report['error']}", file=out)
        print(f"Erreur ({report['file']}) : {report['error']}", file=err)


def _process_file(
    engine: Engine,
    path: Path,
    *,
    season: int,
    label: str,
    apply: bool,
    mapping_index: dict[tuple[str, str], list[tuple[str, str]]],
    corrections: dict[str, dict[str, datetime]],
    out: TextIO,
    err: TextIO,
    database_url: str,
) -> bool:
    started_at = datetime.now(timezone.utc)
    file_name = path.name
    report: dict[str, Any] = {
        "file": file_name,
        "sha256": "",
        "rows_read": 0,
        "rows_accepted": 0,
        "rows_rejected": 0,
        "rejected": [],
        "ignored_columns": 0,
        "created": 0,
        "updated": 0,
        "unchanged": 0,
        "warnings": [],
        "discrepancies": [],
        "status": "failed",
    }

    try:
        raw_bytes = path.read_bytes()
    except OSError as exc:
        report["error"] = (
            f"fichier illisible : {path} ({exc.strerror or type(exc).__name__})"
        )
        if apply:
            _record_import_run(
                engine,
                file_name=file_name,
                sha256="",
                status="failed",
                started_at=started_at,
                rows_total=0,
                rows_accepted=0,
                rows_rejected=0,
                report=report,
                database_url=database_url,
                err=err,
            )
        _print_report(report, out, err)
        return False

    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    report["sha256"] = sha256

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        report["error"] = (
            f"fichier illisible : encodage UTF-8 invalide ({file_name})"
        )
        if apply:
            _record_import_run(
                engine,
                file_name=file_name,
                sha256=sha256,
                status="failed",
                started_at=started_at,
                rows_total=0,
                rows_accepted=0,
                rows_rejected=0,
                report=report,
                database_url=database_url,
                err=err,
            )
        _print_report(report, out, err)
        return False

    rows, ignored_columns = _parse_csv_text(text)
    report["ignored_columns"] = ignored_columns
    report["rows_read"] = len(rows)

    seen_pids: set[str] = set()
    duplicates: list[bool] = []
    for _line_no, values in rows:
        pid = _make_provider_id(values, label)
        if pid in seen_pids:
            duplicates.append(True)
        else:
            seen_pids.add(pid)
            duplicates.append(False)

    session = Session(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        outcome = _process_records(
            session,
            out=out,
            season=season,
            label=label,
            rows=rows,
            duplicates=duplicates,
            mapping_index=mapping_index,
            corrections=corrections,
        )
        report.update(outcome)
        if outcome["rejected"]:
            session.rollback()
            report["status"] = "failed"
            if apply:
                _record_import_run(
                    engine,
                    file_name=file_name,
                    sha256=sha256,
                    status="failed",
                    started_at=started_at,
                    rows_total=report["rows_read"],
                    rows_accepted=report["rows_accepted"],
                    rows_rejected=report["rows_rejected"],
                    report=report,
                    database_url=database_url,
                    err=err,
                )
            _print_report(report, out, err)
            return False

        report["status"] = "completed"
        if apply:
            session.add(
                db.ImportRun(
                    provider=PROVIDER,
                    file_name=file_name,
                    file_sha256=sha256,
                    status="completed",
                    started_at=started_at,
                    finished_at=datetime.now(timezone.utc),
                    rows_total=report["rows_read"],
                    rows_accepted=report["rows_accepted"],
                    rows_rejected=report["rows_rejected"],
                    report=report,
                )
            )
            session.commit()
        else:
            session.rollback()
        _print_report(report, out, err)
        return True
    except Exception as exc:
        try:
            session.rollback()
        except Exception:
            pass
        report["status"] = "failed"
        report["error"] = _sanitize_error(exc, database_url)
        if apply:
            _record_import_run(
                engine,
                file_name=file_name,
                sha256=sha256,
                status="failed",
                started_at=started_at,
                rows_total=report["rows_read"],
                rows_accepted=report["rows_accepted"],
                rows_rejected=report["rows_rejected"],
                report=report,
                database_url=database_url,
                err=err,
            )
        _print_report(report, out, err)
        return False
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Moteur propre à l'importeur (jamais celui de db.py) + orchestration
# ---------------------------------------------------------------------------


def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


def _create_import_engine(url: str) -> Engine:
    kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if url.lower().startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url or url in {"sqlite://", "sqlite:"}:
            kwargs["poolclass"] = StaticPool
        engine = create_engine(url, **kwargs)
        event.listen(engine, "connect", _enable_sqlite_foreign_keys)
        return engine
    return create_engine(url, **kwargs)


def _check_schema(engine: Engine) -> None:
    try:
        existing = set(inspect(engine).get_table_names())
    except Exception:
        raise ImporterError("Impossible d'inspecter la base de données.") from None
    missing = [table for table in REQUIRED_TABLES if table not in existing]
    if missing:
        raise ImporterError(
            "Schéma incomplet : tables manquantes ("
            + ", ".join(missing)
            + "). Appliquez les migrations Alembic avant l'import."
        )


def run_import(
    season: int,
    files: Sequence[str | Path],
    *,
    apply: bool = False,
    database_url: str | None = None,
    mapping_path: str | Path | None = None,
    corrections_path: str | Path | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
    allow_host: str | None = None,
) -> int:
    """Orchestre l'import ; retourne 0 si tous les fichiers réussissent."""
    out_stream = out if out is not None else sys.stdout
    err_stream = err if err is not None else sys.stderr

    raw_url = database_url if database_url is not None else (os.environ.get("DATABASE_URL") or "")
    url = validate_database_url(raw_url, allow_host=allow_host)
    print(
        f"Base de données : {describe_database_target(url)}",
        file=out_stream,
    )
    print(
        "Mode : " + ("application (--apply)" if apply else "simulation (aucune écriture)"),
        file=out_stream,
    )

    mapping_index = _load_club_mapping(
        Path(mapping_path) if mapping_path is not None else None
    )
    corrections = _load_corrections(
        Path(corrections_path) if corrections_path is not None else None
    )

    try:
        engine = _create_import_engine(url)
    except Exception:
        raise ImporterError("Impossible de créer le moteur de base de données.") from None

    try:
        _check_schema(engine)
        label = f"{season}-{season + 1}"
        all_ok = True
        for file_arg in files:
            ok = _process_file(
                engine,
                Path(file_arg),
                season=season,
                label=label,
                apply=apply,
                mapping_index=mapping_index,
                corrections=corrections,
                out=out_stream,
                err=err_stream,
                database_url=url,
            )
            if not ok:
                all_ok = False
        return 0 if all_ok else 1
    finally:
        engine.dispose()
