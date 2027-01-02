"""Socle d'import Pitchside (ticket DB-06).

Ce module ne connaît aucune source particulière : il porte la validation de
``DATABASE_URL``, le contrôle d'hôte, le moteur d'import, le contrôle du
schéma, la simulation par défaut, la transaction par fichier, le respect de
``locked_fields``, l'écriture dans ``import_runs``, le rapport et les
fonctions de synchronisation par type d'entité.

Aucune dépendance externe hors SQLAlchemy et bibliothèque standard.
Aucun accès réseau.
"""

from __future__ import annotations

import hashlib
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence, TextIO

from sqlalchemy import create_engine, event, inspect, select
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import db
from competitions import get_competition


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

_SCORE_FIELDS = ("home_score", "away_score", "home_ht_score", "away_ht_score")


class ImporterError(Exception):
    """Erreur bloquante (configuration, schéma, fichier de référence)."""


class _RowError(Exception):
    """Rejet d'une ligne avec motif stable."""


# ---------------------------------------------------------------------------
# Dataclasses normalisées (source-agnostiques)
# ---------------------------------------------------------------------------


@dataclass
class CompetitionInput:
    code: str
    name: str | None = None
    country: str | None = None


@dataclass
class SeasonInput:
    start_year: int
    label: str | None = None


@dataclass
class ClubInput:
    provider_id: str
    csv_name: str | None = None
    country: str | None = None


@dataclass
class MatchInput:
    line: int
    provider_id: str
    match_date: date
    kickoff_utc: datetime | None
    status: str
    home: ClubInput
    away: ClubInput
    home_score: int | None = None
    away_score: int | None = None
    home_ht_score: int | None = None
    away_ht_score: int | None = None
    matchday: int | None = None
    warnings: list[str] = field(default_factory=list)
    extra: dict[str, Any] | None = None


@dataclass
class NormalizedFile:
    file_name: str
    competition: CompetitionInput
    season: SeasonInput
    matches: list[MatchInput] = field(default_factory=list)
    rejected: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    rows_read: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Validation de DATABASE_URL (jamais affichée en entier, jamais de mot de passe)
# ---------------------------------------------------------------------------


def validate_database_url(database_url: str, allow_host: str | None = None) -> str:
    """Valide DATABASE_URL : SQLite ou hôte autorisé uniquement.

    Mêmes règles que l'ancien importateur football-data.co.uk. Les messages
    d'erreur ne contiennent jamais l'URL complète ni le mot de passe.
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
# Helpers de valeurs
# ---------------------------------------------------------------------------


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _fmt(value: Any) -> str:
    if isinstance(value, datetime):
        return _as_utc(value).isoformat().replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _effective_match_date(match_input: MatchInput) -> date:
    if match_input.kickoff_utc is not None:
        return _as_utc(match_input.kickoff_utc).date()
    return match_input.match_date


# ---------------------------------------------------------------------------
# Cache de références (préchargé une fois par fichier)
# ---------------------------------------------------------------------------


@dataclass
class ReferenceCache:
    provider: str
    loaded: bool = False
    loaded_seasons: set[int] = field(default_factory=set)
    competitions: dict[str, db.Competition] = field(default_factory=dict)
    seasons: dict[tuple[int, int], db.Season] = field(default_factory=dict)
    clubs_by_id: dict[int, db.Club] = field(default_factory=dict)
    clubs_by_name_country: dict[tuple[str, str | None], list[db.Club]] = field(
        default_factory=dict
    )
    club_by_external: dict[str, db.Club] = field(default_factory=dict)
    club_external_by_club: dict[int, str] = field(default_factory=dict)
    matches_by_id: dict[int, db.Match] = field(default_factory=dict)
    matches_by_clubs: dict[tuple[int, int, int], list[db.Match]] = field(
        default_factory=dict
    )
    match_by_external: dict[str, db.Match] = field(default_factory=dict)
    match_external_by_match: dict[int, str] = field(default_factory=dict)
    club_competitions: set[tuple[int, str]] = field(default_factory=set)


def preload_references(session: Session, provider: str, cache: ReferenceCache) -> None:
    """Précharge en une passe compétitions, clubs, identifiants et associations."""
    for competition in session.scalars(select(db.Competition)).all():
        cache.competitions[competition.code] = competition

    for season in session.scalars(select(db.Season)).all():
        cache.seasons[(season.competition_id, season.start_year)] = season

    for club in session.scalars(select(db.Club)).all():
        cache.clubs_by_id[club.id] = club
        cache.clubs_by_name_country.setdefault((club.name, club.country), []).append(club)

    club_ext_rows = session.execute(
        select(db.ClubExternalId, db.Club)
        .join(db.Club, db.ClubExternalId.club_id == db.Club.id)
        .where(db.ClubExternalId.provider == provider)
    ).all()
    for external, club in club_ext_rows:
        cache.club_by_external[external.provider_id] = club
        cache.club_external_by_club[club.id] = external.provider_id
        cache.clubs_by_id[club.id] = club

    for link in session.scalars(select(db.ClubCompetition)).all():
        cache.club_competitions.add((link.club_id, link.competition_code))

    match_ext_rows = session.execute(
        select(db.MatchExternalId, db.Match)
        .join(db.Match, db.MatchExternalId.match_id == db.Match.id)
        .where(db.MatchExternalId.provider == provider)
    ).all()
    for external, match in match_ext_rows:
        cache.match_by_external[external.provider_id] = match
        cache.match_external_by_match[match.id] = external.provider_id
        cache.matches_by_id[match.id] = match
    cache.loaded = True


def preload_season_matches(
    session: Session, cache: ReferenceCache, season: db.Season
) -> None:
    """Précharge les matchs existants de la saison (une seule requête)."""
    if season.id in cache.loaded_seasons:
        return
    matches = session.scalars(
        select(db.Match).where(db.Match.season_id == season.id)
    ).all()
    for match in matches:
        cache.matches_by_id[match.id] = match
        key = (match.season_id, match.home_club_id, match.away_club_id)
        bucket = cache.matches_by_clubs.setdefault(key, [])
        if match not in bucket:
            bucket.append(match)
    cache.loaded_seasons.add(season.id)


# ---------------------------------------------------------------------------
# Synchronisation par type d'entité (fonctions séparées et indépendantes)
# ---------------------------------------------------------------------------


def sync_competitions(
    session: Session, cache: ReferenceCache, competition_input: CompetitionInput
) -> db.Competition:
    """get_or_create une compétition par code ; ne l'écrase jamais si existante."""
    code = competition_input.code.strip()
    cached = cache.competitions.get(code)
    if cached is not None:
        return cached
    existing = session.scalars(
        select(db.Competition).where(db.Competition.code == code)
    ).first()
    if existing is not None:
        cache.competitions[code] = existing
        return existing
    reference = get_competition(code)
    name = competition_input.name
    if not name:
        name = reference.name if reference is not None else code
    country = competition_input.country
    if country is None and reference is not None:
        country = reference.country
    created = db.Competition(
        code=code,
        name=name,
        country=country,
        source=cache.provider,
        extra={},
        locked_fields=[],
    )
    session.add(created)
    session.flush()
    cache.competitions[code] = created
    return created


def sync_seasons(
    session: Session,
    cache: ReferenceCache,
    competition: db.Competition,
    season_input: SeasonInput,
) -> db.Season:
    """get_or_create une saison par (competition_id, start_year)."""
    key = (competition.id, season_input.start_year)
    cached = cache.seasons.get(key)
    if cached is not None:
        return cached
    existing = session.scalars(
        select(db.Season).where(
            db.Season.competition_id == competition.id,
            db.Season.start_year == season_input.start_year,
        )
    ).first()
    if existing is not None:
        cache.seasons[key] = existing
        return existing
    label = season_input.label or f"{season_input.start_year}/{season_input.start_year + 1}"
    created = db.Season(
        competition_id=competition.id,
        start_year=season_input.start_year,
        label=label,
        source=cache.provider,
        extra={},
        locked_fields=[],
    )
    session.add(created)
    session.flush()
    cache.seasons[key] = created
    return created


def resolve_club(
    session: Session, cache: ReferenceCache, club_input: ClubInput
) -> db.Club:
    """Résout un club : identifiant externe connu d'abord, sinon ligne CSV."""
    if not cache.loaded:
        preload_references(session, cache.provider, cache)
    provider_id = (club_input.provider_id or "").strip()
    if provider_id:
        known = cache.club_by_external.get(provider_id)
        if known is not None:
            return known

    csv_name = (club_input.csv_name or "").strip() if club_input.csv_name is not None else ""
    if not csv_name:
        raise _RowError(f"club inconnu : {club_input.provider_id}")
    country = club_input.country
    if isinstance(country, str):
        country = country.strip() or None

    candidates = cache.clubs_by_name_country.get((csv_name, country), [])
    club: db.Club | None = None
    if candidates:
        club = sorted(candidates, key=lambda item: item.id or 0)[0]
    else:
        club = db.Club(
            name=csv_name,
            country=country,
            source=cache.provider,
            data_complete=False,
            extra={},
            locked_fields=[],
        )
        session.add(club)
        session.flush()
        cache.clubs_by_id[club.id] = club
        cache.clubs_by_name_country.setdefault((club.name, club.country), []).append(club)

    if provider_id:
        if club.id not in cache.club_external_by_club:
            session.add(
                db.ClubExternalId(
                    club_id=club.id,
                    provider=cache.provider,
                    provider_id=provider_id,
                )
            )
            session.flush()
            cache.club_external_by_club[club.id] = provider_id
        cache.club_by_external[provider_id] = club
    return club


def sync_clubs(
    session: Session, cache: ReferenceCache, clubs: Iterable[ClubInput]
) -> dict[str, db.Club]:
    """Résout une collection de clubs (les rejets lèvent _RowError)."""
    resolved: dict[str, db.Club] = {}
    for club_input in clubs:
        club = resolve_club(session, cache, club_input)
        resolved[club_input.provider_id] = club
    return resolved


def ensure_club_competition(
    session: Session, cache: ReferenceCache, club_id: int, competition_code: str
) -> None:
    key = (club_id, competition_code)
    if key in cache.club_competitions:
        return
    session.add(
        db.ClubCompetition(club_id=club_id, competition_code=competition_code)
    )
    session.flush()
    cache.club_competitions.add(key)


# ---------------------------------------------------------------------------
# Synchronisation des matchs
# ---------------------------------------------------------------------------


@dataclass
class MatchSyncResult:
    accepted: int = 0
    rejected: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    attached: int = 0


def _record_discrepancy(
    line: int,
    field_name: str,
    existing_value: Any,
    incoming_value: Any,
    discrepancies: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
) -> None:
    existing_fmt = _fmt(existing_value)
    incoming_fmt = _fmt(incoming_value)
    discrepancies.append(
        {
            "line": line,
            "field": field_name,
            "existing": existing_fmt,
            "incoming": incoming_fmt,
        }
    )
    warnings.append(
        {
            "line": line,
            "reason": (
                f"écart avec le match existant : {field_name} "
                f"(existant={existing_fmt}, entrant={incoming_fmt})"
            ),
        }
    )


def _apply_match_update(
    match: db.Match,
    incoming: MatchInput,
    incoming_date: date,
    provider: str,
) -> bool:
    """Met à jour un match de la même source ; valeurs None jamais effacées."""
    changed = False
    locks = set(match.locked_fields or [])

    if incoming.status and "status" not in locks and match.status != incoming.status:
        match.status = incoming.status
        changed = True

    if incoming.status == "CANCELLED":
        # Remise à zéro des scores uniquement si le statut effectif est CANCELLED
        # (un statut verrouillé conservé à FINISHED ne doit pas effacer les scores).
        if match.status == "CANCELLED":
            for field_name in _SCORE_FIELDS:
                if field_name in locks:
                    continue
                if getattr(match, field_name) is not None:
                    setattr(match, field_name, None)
                    changed = True
    else:
        for field_name in _SCORE_FIELDS:
            value = getattr(incoming, field_name)
            if value is None or field_name in locks:
                continue
            if getattr(match, field_name) != value:
                setattr(match, field_name, value)
                changed = True

    if incoming.kickoff_utc is not None:
        incoming_kickoff = _as_utc(incoming.kickoff_utc)
        if "kickoff_utc" not in locks:
            stored_kickoff = (
                _as_utc(match.kickoff_utc) if match.kickoff_utc is not None else None
            )
            if stored_kickoff != incoming_kickoff:
                match.kickoff_utc = incoming_kickoff
                changed = True
        if "match_date" not in locks and match.match_date != incoming_date:
            match.match_date = incoming_date
            changed = True
    # Si kickoff_utc entrant est None : ni kickoff existant ni match_date modifiés.

    if (
        incoming.matchday is not None
        and "matchday" not in locks
        and match.matchday != incoming.matchday
    ):
        match.matchday = incoming.matchday
        changed = True

    if incoming.extra is not None and "extra" not in locks:
        merged = dict(match.extra or {})
        extra_changed = False
        for key, value in incoming.extra.items():
            if value is None:
                continue
            if merged.get(key) != value:
                merged[key] = value
                extra_changed = True
        if extra_changed:
            match.extra = merged
            changed = True

    if match.source is None and "source" not in locks:
        match.source = provider
        changed = True

    return changed


def _attach_match(
    session: Session,
    cache: ReferenceCache,
    match: db.Match,
    incoming: MatchInput,
    incoming_date: date,
    discrepancies: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
) -> None:
    """Rattache un match existant d'une autre source sans modifier ses champs."""
    session.add(
        db.MatchExternalId(
            match_id=match.id,
            provider=cache.provider,
            provider_id=incoming.provider_id,
        )
    )
    session.flush()
    cache.match_by_external[incoming.provider_id] = match
    cache.match_external_by_match[match.id] = incoming.provider_id

    line = incoming.line
    if match.status != incoming.status:
        _record_discrepancy(
            line, "status", match.status, incoming.status, discrepancies, warnings
        )
    for field_name in _SCORE_FIELDS:
        incoming_value = getattr(incoming, field_name)
        if incoming_value is None:
            continue
        existing_value = getattr(match, field_name)
        if existing_value != incoming_value:
            _record_discrepancy(
                line,
                field_name,
                existing_value,
                incoming_value,
                discrepancies,
                warnings,
            )
    if incoming.matchday is not None and match.matchday != incoming.matchday:
        _record_discrepancy(
            line,
            "matchday",
            match.matchday,
            incoming.matchday,
            discrepancies,
            warnings,
        )
    if incoming.kickoff_utc is not None:
        incoming_kickoff = _as_utc(incoming.kickoff_utc)
        existing_kickoff = (
            _as_utc(match.kickoff_utc) if match.kickoff_utc is not None else None
        )
        if existing_kickoff != incoming_kickoff:
            _record_discrepancy(
                line,
                "kickoff_utc",
                existing_kickoff,
                incoming_kickoff,
                discrepancies,
                warnings,
            )
    if match.match_date != incoming_date:
        _record_discrepancy(
            line,
            "match_date",
            match.match_date,
            incoming_date,
            discrepancies,
            warnings,
        )


def _create_match(
    session: Session,
    cache: ReferenceCache,
    season: db.Season,
    home: db.Club,
    away: db.Club,
    incoming: MatchInput,
    incoming_date: date,
) -> db.Match:
    extra = dict(incoming.extra) if incoming.extra else {}
    kickoff = _as_utc(incoming.kickoff_utc) if incoming.kickoff_utc is not None else None
    created = db.Match(
        season_id=season.id,
        home_club_id=home.id,
        away_club_id=away.id,
        match_date=incoming_date,
        kickoff_utc=kickoff,
        status=incoming.status,
        home_score=incoming.home_score,
        away_score=incoming.away_score,
        home_ht_score=incoming.home_ht_score,
        away_ht_score=incoming.away_ht_score,
        matchday=incoming.matchday,
        source=cache.provider,
        extra=extra,
        locked_fields=[],
    )
    session.add(created)
    session.flush()
    session.add(
        db.MatchExternalId(
            match_id=created.id,
            provider=cache.provider,
            provider_id=incoming.provider_id,
        )
    )
    session.flush()
    cache.matches_by_id[created.id] = created
    cache.match_by_external[incoming.provider_id] = created
    cache.match_external_by_match[created.id] = incoming.provider_id
    key = (season.id, home.id, away.id)
    cache.matches_by_clubs.setdefault(key, []).append(created)
    return created


def _has_club_day_conflict(
    cache: ReferenceCache,
    season_id: int,
    incoming: MatchInput,
    home_id: int,
    away_id: int,
    match_date: date,
    exclude_match_id: int | None,
) -> bool:
    """Vrai si un autre match non annulé de la saison joue déjà un club ce jour-là."""
    if incoming.status == "CANCELLED":
        return False
    incoming_club_ids = {home_id, away_id}
    for other in cache.matches_by_id.values():
        if other.season_id != season_id:
            continue
        if exclude_match_id is not None and other.id == exclude_match_id:
            continue
        if other.status == "CANCELLED":
            continue
        if other.match_date != match_date:
            continue
        if incoming_club_ids & {other.home_club_id, other.away_club_id}:
            return True
    return False


def sync_matches(
    session: Session,
    cache: ReferenceCache,
    *,
    season: db.Season,
    competition: db.Competition,
    matches: Sequence[MatchInput],
    rejected: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
    discrepancies: list[dict[str, Any]],
) -> MatchSyncResult:
    """Synchronise les matchs d'un fichier en n'utilisant que le cache."""
    if not cache.loaded:
        preload_references(session, cache.provider, cache)
    preload_season_matches(session, cache, season)
    result = MatchSyncResult()
    seen_provider_ids: set[str] = set()

    for incoming in matches:
        line = incoming.line
        if incoming.provider_id in seen_provider_ids:
            rejected.append({"line": line, "reason": "match en double"})
            result.rejected += 1
            continue
        seen_provider_ids.add(incoming.provider_id)

        reasons: list[str] = []
        home: db.Club | None = None
        away: db.Club | None = None
        try:
            home = resolve_club(session, cache, incoming.home)
        except _RowError as exc:
            reasons.append(str(exc))
        try:
            away = resolve_club(session, cache, incoming.away)
        except _RowError as exc:
            reasons.append(str(exc))
        if home is not None and away is not None and home.id == away.id:
            if "clubs identiques" not in reasons:
                reasons.append("clubs identiques")
        if reasons or home is None or away is None:
            rejected.append({"line": line, "reason": "; ".join(reasons)})
            result.rejected += 1
            continue

        incoming_date = _effective_match_date(incoming)

        existing = cache.match_by_external.get(incoming.provider_id)
        if existing is not None:
            if existing.source in (cache.provider, None):
                locks = existing.locked_fields or []
                if incoming.kickoff_utc is not None and "match_date" not in locks:
                    final_date = incoming_date
                else:
                    final_date = existing.match_date
            else:
                final_date = existing.match_date
            if _has_club_day_conflict(
                cache,
                season.id,
                incoming,
                home.id,
                away.id,
                final_date,
                existing.id,
            ):
                rejected.append(
                    {"line": line, "reason": "club jouant deux fois le même jour"}
                )
                result.rejected += 1
                continue
            if existing.source in (cache.provider, None):
                changed = _apply_match_update(
                    existing, incoming, incoming_date, cache.provider
                )
                if changed:
                    result.updated += 1
                else:
                    result.unchanged += 1
            else:
                # Match d'une autre source déjà lié à cet identifiant : ne rien écraser.
                result.unchanged += 1
            ensure_club_competition(session, cache, home.id, competition.code)
            ensure_club_competition(session, cache, away.id, competition.code)
            result.accepted += 1
            warnings.extend(
                {"line": line, "reason": warning} for warning in incoming.warnings
            )
            continue

        key = (season.id, home.id, away.id)
        candidates = [
            candidate
            for candidate in cache.matches_by_clubs.get(key, [])
            if candidate.id not in cache.match_external_by_match
        ]

        if not candidates:
            if _has_club_day_conflict(
                cache,
                season.id,
                incoming,
                home.id,
                away.id,
                incoming_date,
                None,
            ):
                rejected.append(
                    {"line": line, "reason": "club jouant deux fois le même jour"}
                )
                result.rejected += 1
                continue
            _create_match(
                session, cache, season, home, away, incoming, incoming_date
            )
            ensure_club_competition(session, cache, home.id, competition.code)
            ensure_club_competition(session, cache, away.id, competition.code)
            result.created += 1
            result.accepted += 1
            warnings.extend(
                {"line": line, "reason": warning} for warning in incoming.warnings
            )
            continue

        same_date = [
            candidate for candidate in candidates if candidate.match_date == incoming_date
        ]
        if len(same_date) == 1:
            target = same_date[0]
            if _has_club_day_conflict(
                cache,
                season.id,
                incoming,
                home.id,
                away.id,
                target.match_date,
                target.id,
            ):
                rejected.append(
                    {"line": line, "reason": "club jouant deux fois le même jour"}
                )
                result.rejected += 1
                continue
            _attach_match(
                session, cache, target, incoming, incoming_date, discrepancies, warnings
            )
            ensure_club_competition(session, cache, home.id, competition.code)
            ensure_club_competition(session, cache, away.id, competition.code)
            result.attached += 1
            result.accepted += 1
            warnings.extend(
                {"line": line, "reason": warning} for warning in incoming.warnings
            )
            continue

        if len(same_date) > 1:
            reason = "match existant ambigu"
        else:
            reason = "date différente du match existant"
        rejected.append({"line": line, "reason": reason})
        result.rejected += 1

    return result


# ---------------------------------------------------------------------------
# Rapport, import_runs, traitement d'un fichier
# ---------------------------------------------------------------------------

_CORE_REPORT_KEYS = frozenset(
    {
        "file",
        "provider",
        "source",
        "source_commit",
        "commit",
        "sha256",
        "rows_read",
        "rows_accepted",
        "rows_rejected",
        "created",
        "updated",
        "unchanged",
        "attached",
        "rejected",
        "warnings",
        "discrepancies",
        "status",
        "error",
    }
)


def _initial_report(file_name: str, provider: str, source_commit: str) -> dict[str, Any]:
    return {
        "file": file_name,
        "provider": provider,
        "source": provider,
        "source_commit": source_commit,
        "commit": source_commit,
        "sha256": "",
        "rows_read": 0,
        "rows_accepted": 0,
        "rows_rejected": 0,
        "created": 0,
        "updated": 0,
        "unchanged": 0,
        "attached": 0,
        "rejected": [],
        "warnings": [],
        "discrepancies": [],
        "status": "failed",
    }


def _record_import_run(
    engine: Engine,
    *,
    provider: str,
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
                provider=provider,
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
    print(f"  SHA256 : {report.get('sha256', '')}", file=out)
    print(f"  Commit source : {report.get('source_commit', '')}", file=out)
    print(
        "  Lignes lues : "
        f"{report['rows_read']} | acceptées : {report['rows_accepted']} "
        f"| rejetées : {report['rows_rejected']}",
        file=out,
    )
    print(
        "  Matchs : "
        f"créés={report['created']}, mis à jour={report['updated']}, "
        f"inchangés={report['unchanged']}, rattachés={report['attached']}",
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
    if report["discrepancies"]:
        print("  Écarts avec des matchs existants :", file=out)
        for item in report["discrepancies"]:
            print(
                f"    - ligne {item['line']} : {item['field']} "
                f"(existant={item['existing']}, entrant={item['incoming']})",
                file=out,
            )
    if report.get("error"):
        print(f"  Erreur : {report['error']}", file=out)
        print(f"Erreur ({report['file']}) : {report['error']}", file=err)


def _process_file(
    engine: Engine,
    path: Path,
    *,
    season: int,
    converter: Callable[[Path, int], NormalizedFile],
    provider: str,
    source_commit: str,
    apply: bool,
    out: TextIO,
    err: TextIO,
    database_url: str,
) -> bool:
    started_at = datetime.now(timezone.utc)
    file_name = path.name
    report = _initial_report(file_name, provider, source_commit)

    try:
        raw_bytes = path.read_bytes()
    except OSError as exc:
        report["error"] = (
            f"fichier illisible : {path} ({exc.strerror or type(exc).__name__})"
        )
        if apply:
            _record_import_run(
                engine,
                provider=provider,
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
        normalized = converter(path, season)
    except Exception as exc:
        # Y compris ImporterError (JSON invalide, ligue inconnue, fichier
        # illisible...) : échec du fichier courant sans interrompre la boucle.
        report["status"] = "failed"
        report["error"] = _sanitize_error(exc, database_url)
        report["rows_accepted"] = 0
        report["created"] = 0
        report["updated"] = 0
        report["unchanged"] = 0
        report["attached"] = 0
        if apply:
            _record_import_run(
                engine,
                provider=provider,
                file_name=file_name,
                sha256=sha256,
                status="failed",
                started_at=started_at,
                rows_total=report["rows_read"],
                rows_accepted=0,
                rows_rejected=report["rows_rejected"],
                report=report,
                database_url=database_url,
                err=err,
            )
        _print_report(report, out, err)
        return False

    metadata = normalized.metadata or {}
    for key, value in metadata.items():
        if key not in _CORE_REPORT_KEYS:
            report[key] = value

    report["rows_read"] = normalized.rows_read
    rejected: list[dict[str, Any]] = [dict(item) for item in normalized.rejected]
    warnings: list[dict[str, Any]] = [dict(item) for item in normalized.warnings]
    discrepancies: list[dict[str, Any]] = []

    session = Session(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        cache = ReferenceCache(provider=provider)
        preload_references(session, provider, cache)
        competition = sync_competitions(session, cache, normalized.competition)
        season_obj = sync_seasons(session, cache, competition, normalized.season)
        preload_season_matches(session, cache, season_obj)

        sync_result = sync_matches(
            session,
            cache,
            season=season_obj,
            competition=competition,
            matches=normalized.matches,
            rejected=rejected,
            warnings=warnings,
            discrepancies=discrepancies,
        )
        report.update(
            {
                "rows_accepted": sync_result.accepted,
                "rows_rejected": len(rejected),
                "created": sync_result.created,
                "updated": sync_result.updated,
                "unchanged": sync_result.unchanged,
                "attached": sync_result.attached,
                "rejected": rejected,
                "warnings": warnings,
                "discrepancies": discrepancies,
            }
        )

        if rejected:
            session.rollback()
            report["status"] = "failed"
            # Compteurs d'écriture remis à zéro : la transaction est annulée.
            report["rows_accepted"] = 0
            report["created"] = 0
            report["updated"] = 0
            report["unchanged"] = 0
            report["attached"] = 0
            report["rows_rejected"] = len(rejected)
            if apply:
                _record_import_run(
                    engine,
                    provider=provider,
                    file_name=file_name,
                    sha256=sha256,
                    status="failed",
                    started_at=started_at,
                    rows_total=report["rows_read"],
                    rows_accepted=0,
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
                    provider=provider,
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
        report["rejected"] = rejected
        report["warnings"] = warnings
        report["discrepancies"] = discrepancies
        report["rows_accepted"] = 0
        report["created"] = 0
        report["updated"] = 0
        report["unchanged"] = 0
        report["attached"] = 0
        report["rows_rejected"] = len(rejected)
        if apply:
            _record_import_run(
                engine,
                provider=provider,
                file_name=file_name,
                sha256=sha256,
                status="failed",
                started_at=started_at,
                rows_total=report["rows_read"],
                rows_accepted=0,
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
    converter: Callable[[Path, int], NormalizedFile],
    provider: str,
    source_commit: str,
    apply: bool = False,
    allow_host: str | None = None,
    database_url: str | None = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """Orchestre l'import ; retourne 0 si tous les fichiers réussissent."""
    out_stream = out if out is not None else sys.stdout
    err_stream = err if err is not None else sys.stderr

    if not isinstance(source_commit, str) or not source_commit.strip():
        raise ImporterError(
            "Commit source manquant : fournissez --source-commit (hash du commit)."
        )
    source_commit = source_commit.strip()

    raw_url = (
        database_url
        if database_url is not None
        else (os.environ.get("DATABASE_URL") or "")
    )
    url = validate_database_url(raw_url, allow_host=allow_host)
    print(
        f"Base de données : {describe_database_target(url)}",
        file=out_stream,
    )
    print(
        "Mode : "
        + ("application (--apply)" if apply else "simulation (aucune écriture)"),
        file=out_stream,
    )

    try:
        engine = _create_import_engine(url)
    except Exception:
        raise ImporterError("Impossible de créer le moteur de base de données.") from None

    try:
        _check_schema(engine)
        all_ok = True
        for file_arg in files:
            ok = _process_file(
                engine,
                Path(file_arg),
                season=season,
                converter=converter,
                provider=provider,
                source_commit=source_commit,
                apply=apply,
                out=out_stream,
                err=err_stream,
                database_url=url,
            )
            if not ok:
                all_ok = False
        return 0 if all_ok else 1
    finally:
        engine.dispose()

