"""Tests DB-02 : importateur football-data.co.uk (CSV locaux fictifs).

Aucun réseau, aucune vraie donnée de résultats : les CSV sont écrits dans
``tmp_path`` avec des clubs réels de ``importers/club_mapping.csv`` et des
résultats inventés. Chaque test utilise une base SQLite temporaire créée par
``db.init_db()`` (jamais par l'importeur lui-même).
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import sys
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Iterator

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TEST_JWT_SECRET = "pitchside-test-secret-0123456789abcdefghijklmnopqrstuvwxyz"
PROD_ORIGIN = "https://hamadaltaa.github.io"

# Configuration obligatoire AVANT l'import de db (même méthode que les autres
# modules de Tests/).
os.environ["APP_ENV"] = "test"
os.environ["JWT_SECRET"] = TEST_JWT_SECRET
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["CORS_ORIGINS"] = (
    f"{PROD_ORIGIN},http://localhost:5500,http://127.0.0.1:5500"
)
os.environ.pop("MIGRATION_DATABASE_URL", None)

import sqlalchemy as sa  # noqa: E402

import db  # noqa: E402
import import_matches  # noqa: E402
from importers import football_data_uk  # noqa: E402

PROVIDER = "football-data.co.uk"

ALLOWED_COLUMNS = (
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
)

EXPECTED_DB_TABLES = {
    "users",
    "user_favorites",
    "clubs",
    "club_competitions",
    "players",
    "club_external_ids",
    "player_external_ids",
    "competitions",
    "seasons",
    "matches",
    "match_team_stats",
    "match_external_ids",
    "import_runs",
}

DATA_TABLES = (
    "clubs",
    "club_competitions",
    "club_external_ids",
    "competitions",
    "seasons",
    "matches",
    "match_team_stats",
    "match_external_ids",
)

BETTING_PATTERN = re.compile(r"(?i)(bet|odds|cote|bookmaker|wager|stake|pari)")


def _sqlite_url(database_path: Path) -> str:
    return f"sqlite:///{database_path.as_posix()}"


@pytest.fixture()
def database(tmp_path, monkeypatch):
    database_path = tmp_path / "pitchside_import.db"
    url = _sqlite_url(database_path)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.delenv("MIGRATION_DATABASE_URL", raising=False)

    db.dispose_engine()
    try:
        db.init_db()
        yield database_path
    finally:
        db.dispose_engine()


@pytest.fixture(autouse=True)
def _dispose_db_engine():
    db.dispose_engine()
    try:
        yield
    finally:
        db.dispose_engine()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


@contextmanager
def _session_for(database_path: Path) -> Iterator[sa.orm.Session]:
    engine = sa.create_engine(_sqlite_url(database_path))
    try:
        with sa.orm.Session(engine, expire_on_commit=False) as session:
            yield session
    finally:
        engine.dispose()


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _write_csv(path: Path, rows, columns=ALLOWED_COLUMNS, encoding="utf-8") -> Path:
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer,
        fieldnames=list(columns),
        extrasaction="ignore",
        lineterminator="\n",
    )
    writer.writeheader()
    for row in rows:
        writer.writerow({column: row.get(column, "") for column in columns})
    with path.open("w", encoding=encoding, newline="") as handle:
        handle.write(buffer.getvalue())
    return path


def _row(**overrides) -> dict[str, str]:
    row = {
        "Div": "E0",
        "Date": "16/08/2025",
        "Time": "15:00",
        "HomeTeam": "Arsenal",
        "AwayTeam": "Chelsea",
        "FTHG": "2",
        "FTAG": "1",
        "FTR": "H",
        "HTHG": "1",
        "HTAG": "0",
        "HTR": "H",
        "Referee": "Test Referee",
        "HS": "12",
        "AS": "8",
        "HST": "5",
        "AST": "3",
        "HF": "10",
        "AF": "12",
        "HC": "6",
        "AC": "4",
        "HY": "2",
        "AY": "3",
        "HR": "0",
        "AR": "0",
    }
    row.update(overrides)
    return row


def _import(capsys, season, files, *, apply=False):
    capsys.readouterr()
    argv = ["--season", str(season)]
    for file_arg in files:
        argv.extend(["--file", str(file_arg)])
    if apply:
        argv.append("--apply")
    code = import_matches.main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _counts(database_path: Path) -> dict[str, int]:
    engine = sa.create_engine(_sqlite_url(database_path))
    try:
        names = [
            name
            for name in sa.inspect(engine).get_table_names()
            if not name.startswith("sqlite_")
        ]
        with engine.connect() as connection:
            return {
                name: connection.execute(
                    sa.text(f'SELECT COUNT(*) FROM "{name}"')
                ).scalar_one()
                for name in names
            }
    finally:
        engine.dispose()


def _import_runs(database_path: Path) -> list[dict]:
    with _session_for(database_path) as session:
        runs = session.scalars(
            sa.select(db.ImportRun).order_by(db.ImportRun.id)
        ).all()
        return [
            {
                "provider": run.provider,
                "file_name": run.file_name,
                "sha256": run.file_sha256,
                "status": run.status,
                "rows_total": run.rows_total,
                "rows_accepted": run.rows_accepted,
                "rows_rejected": run.rows_rejected,
                "report": dict(run.report) if run.report is not None else None,
                "started_at": run.started_at,
                "finished_at": run.finished_at,
            }
            for run in runs
        ]


def _data_snapshot(database_path: Path) -> dict:
    with _session_for(database_path) as session:
        return {
            "competitions": [
                (c.code, c.name, c.country, c.source, c.extra, c.locked_fields)
                for c in session.scalars(
                    sa.select(db.Competition).order_by(db.Competition.id)
                ).all()
            ],
            "seasons": [
                (
                    s.competition_id,
                    s.start_year,
                    s.label,
                    s.source,
                    s.extra,
                    s.locked_fields,
                )
                for s in session.scalars(
                    sa.select(db.Season).order_by(db.Season.id)
                ).all()
            ],
            "clubs": [
                (
                    c.id,
                    c.name,
                    c.country,
                    c.source,
                    c.extra,
                    c.locked_fields,
                    c.data_complete,
                )
                for c in session.scalars(
                    sa.select(db.Club).order_by(db.Club.id)
                ).all()
            ],
            "club_external_ids": sorted(
                (x.club_id, x.provider, x.provider_id)
                for x in session.scalars(sa.select(db.ClubExternalId)).all()
            ),
            "club_competitions": sorted(
                (x.club_id, x.competition_code)
                for x in session.scalars(sa.select(db.ClubCompetition)).all()
            ),
            "matches": [
                (
                    m.id,
                    m.season_id,
                    m.home_club_id,
                    m.away_club_id,
                    m.match_date,
                    _as_utc(m.kickoff_utc),
                    m.status,
                    m.home_score,
                    m.away_score,
                    m.home_ht_score,
                    m.away_ht_score,
                    m.home_penalties,
                    m.away_penalties,
                    m.matchday,
                    m.venue,
                    m.source,
                    m.extra,
                    m.locked_fields,
                )
                for m in session.scalars(
                    sa.select(db.Match).order_by(db.Match.id)
                ).all()
            ],
            "match_external_ids": sorted(
                (x.match_id, x.provider, x.provider_id)
                for x in session.scalars(sa.select(db.MatchExternalId)).all()
            ),
            "match_team_stats": [
                (
                    s.match_id,
                    s.club_id,
                    s.shots,
                    s.shots_on_target,
                    s.fouls,
                    s.corners,
                    s.yellow_cards,
                    s.red_cards,
                    s.source,
                    s.extra,
                    s.locked_fields,
                )
                for s in session.scalars(
                    sa.select(db.MatchTeamStats).order_by(db.MatchTeamStats.id)
                ).all()
            ],
        }


def _assert_no_data_written(database_path: Path) -> None:
    counts = _counts(database_path)
    for table_name in DATA_TABLES:
        assert counts[table_name] == 0, table_name


def _match_by_provider_id(session, provider_id: str):
    external = session.scalars(
        sa.select(db.MatchExternalId).where(
            db.MatchExternalId.provider == PROVIDER,
            db.MatchExternalId.provider_id == provider_id,
        )
    ).one()
    return session.get(db.Match, external.match_id)


# Détection déterministe de valeurs interdites (cotes) dans les cellules.
# On extrait les jetons numériques entiers/décimaux au lieu de chercher une
# sous-chaîne brute : un horodatage "...:00:15.553000" produit le jeton
# "15.553000" (valeur 15.553), jamais le jeton "5.55". Les horodatages ISO
# sont retirés avant l'extraction pour éviter tout faux positif résiduel
# (par ex. une seconde "05" avec microsecondes "550000").
_ISO_DATETIME_RE = re.compile(
    r"\d{4}-\d{2}-\d{2}"
    r"(?:[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?"
)
_TIME_OF_DAY_RE = re.compile(r"(?<!\d)\d{2}:\d{2}:\d{2}(?:\.\d+)?")
_NUMBER_TOKEN_RE = re.compile(
    r"(?<![0-9A-Za-z])\d+(?:[.,]\d+)?(?![0-9A-Za-z])"
)


def _to_decimal(value) -> Decimal | None:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _contains_forbidden_value(value, forbidden: set[Decimal]) -> bool:
    """Vrai si ``value`` contient une valeur numérique interdite (récursif)."""
    if value is None or isinstance(value, bool):
        return False
    if isinstance(value, Decimal):
        return value in forbidden
    if isinstance(value, (int, float)):
        converted = _to_decimal(value)
        return converted is not None and converted in forbidden
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", errors="ignore")
    if isinstance(value, str):
        cleaned = _ISO_DATETIME_RE.sub(" ", value)
        cleaned = _TIME_OF_DAY_RE.sub(" ", cleaned)
        for token in _NUMBER_TOKEN_RE.findall(cleaned):
            converted = _to_decimal(token.replace(",", "."))
            if converted is not None and converted in forbidden:
                return True
        return False
    if isinstance(value, dict):
        return any(
            _contains_forbidden_value(key, forbidden)
            or _contains_forbidden_value(item, forbidden)
            for key, item in value.items()
        )
    if isinstance(value, (list, tuple, set, frozenset)):
        return any(
            _contains_forbidden_value(item, forbidden) for item in value
        )
    return _contains_forbidden_value(str(value), forbidden)


def _scan_engine_for_value(engine, forbidden: set[Decimal]):
    """Retourne les cellules (table, colonne, valeur) contenant une valeur interdite."""
    inspector = sa.inspect(engine)
    table_names = sorted(
        set(inspector.get_table_names()) - {"sqlite_sequence"}
    )
    findings = []
    with engine.connect() as connection:
        for table_name in table_names:
            rows = connection.execute(
                sa.text(f'SELECT * FROM "{table_name}"')
            ).mappings().all()
            for row in rows:
                for column_name, cell in row.items():
                    if _contains_forbidden_value(cell, forbidden):
                        findings.append((table_name, column_name, cell))
    return findings


# ---------------------------------------------------------------------------
# 1. Simulation sans --apply : aucune écriture, y compris import_runs
# ---------------------------------------------------------------------------


def test_simulation_sans_apply_aucune_ecriture(database, capsys):
    csv_path = _write_csv(database.parent / "simulation.csv", [_row()])
    before = _counts(database)
    assert before["clubs"] == 0
    assert before["competitions"] == 0
    assert before["seasons"] == 0
    assert before["matches"] == 0
    assert before["import_runs"] == 0

    code, out, err = _import(capsys, 2025, [csv_path], apply=False)

    assert code == 0
    assert err == ""
    assert _counts(database) == before
    assert _import_runs(database) == []
    assert "simulation" in out.lower()
    assert "Statut : completed" in out
    assert "créés=1" in out
    assert "acceptées : 1" in out
    assert "rejetées : 0" in out


# ---------------------------------------------------------------------------
# 2. Import avec --apply : graphe complet + ImportRun
# ---------------------------------------------------------------------------


def test_import_apply_cree_competition_saison_clubs_match_stats_et_run(database, capsys):
    csv_path = _write_csv(database.parent / "premier.csv", [_row()])
    sha256 = hashlib.sha256(csv_path.read_bytes()).hexdigest()

    code, out, err = _import(capsys, 2025, [csv_path], apply=True)

    assert code == 0
    assert err == ""
    assert "Statut : completed" in out

    with _session_for(database) as session:
        competition = session.scalars(sa.select(db.Competition)).one()
        assert competition.code == "PL"
        assert competition.name == "Premier League"
        assert competition.country == "England"
        assert competition.source == PROVIDER

        season = session.scalars(sa.select(db.Season)).one()
        assert season.competition_id == competition.id
        assert season.start_year == 2025
        assert season.label == "2025/2026"
        assert season.source == PROVIDER

        clubs = {
            club.name: club for club in session.scalars(sa.select(db.Club)).all()
        }
        assert set(clubs) == {"Arsenal FC", "Chelsea FC"}
        for club in clubs.values():
            assert club.country == "England"
            assert club.source == PROVIDER
            assert club.data_complete is False
            assert club.locked_fields == []
        arsenal = clubs["Arsenal FC"]
        chelsea = clubs["Chelsea FC"]

        club_external_ids = sorted(
            (x.club_id, x.provider, x.provider_id)
            for x in session.scalars(sa.select(db.ClubExternalId)).all()
        )
        assert club_external_ids == sorted(
            [
                (arsenal.id, PROVIDER, "Arsenal"),
                (chelsea.id, PROVIDER, "Chelsea"),
            ]
        )

        club_competitions = sorted(
            (x.club_id, x.competition_code)
            for x in session.scalars(sa.select(db.ClubCompetition)).all()
        )
        assert club_competitions == sorted(
            [(arsenal.id, "PL"), (chelsea.id, "PL")]
        )

        match = session.scalars(sa.select(db.Match)).one()
        assert match.season_id == season.id
        assert match.home_club_id == arsenal.id
        assert match.away_club_id == chelsea.id
        assert match.status == "FINISHED"
        assert match.home_score == 2
        assert match.away_score == 1
        assert match.home_ht_score == 1
        assert match.away_ht_score == 0
        assert match.extra == {"referee": "Test Referee"}
        assert match.source == PROVIDER
        assert match.match_date == date(2025, 8, 16)
        assert _as_utc(match.kickoff_utc) == datetime(
            2025, 8, 16, 14, 0, tzinfo=timezone.utc
        )
        assert match.locked_fields == []

        match_external = session.scalars(sa.select(db.MatchExternalId)).one()
        assert match_external.match_id == match.id
        assert match_external.provider == PROVIDER
        assert match_external.provider_id == "E0:2025-2026:Arsenal:Chelsea"

        stats = {
            row.club_id: row
            for row in session.scalars(sa.select(db.MatchTeamStats)).all()
        }
        assert set(stats) == {arsenal.id, chelsea.id}
        home_stats = stats[arsenal.id]
        away_stats = stats[chelsea.id]
        assert home_stats.match_id == match.id
        assert away_stats.match_id == match.id
        assert (
            home_stats.shots,
            home_stats.shots_on_target,
            home_stats.fouls,
            home_stats.corners,
            home_stats.yellow_cards,
            home_stats.red_cards,
        ) == (12, 5, 10, 6, 2, 0)
        assert (
            away_stats.shots,
            away_stats.shots_on_target,
            away_stats.fouls,
            away_stats.corners,
            away_stats.yellow_cards,
            away_stats.red_cards,
        ) == (8, 3, 12, 4, 3, 0)
        assert home_stats.source == PROVIDER
        assert away_stats.source == PROVIDER

    runs = _import_runs(database)
    assert len(runs) == 1
    run = runs[0]
    assert run["provider"] == PROVIDER
    assert run["file_name"] == "premier.csv"
    assert run["sha256"] == sha256
    assert run["status"] == "completed"
    assert run["rows_total"] == 1
    assert run["rows_accepted"] == 1
    assert run["rows_rejected"] == 0
    assert run["started_at"] is not None
    assert run["finished_at"] is not None
    assert run["finished_at"] >= run["started_at"]
    report = run["report"]
    assert report["file"] == "premier.csv"
    assert report["sha256"] == sha256
    assert report["status"] == "completed"
    assert report["rows_read"] == 1
    assert report["rows_accepted"] == 1
    assert report["rows_rejected"] == 0
    assert report["created"] == 1
    assert report["updated"] == 0
    assert report["unchanged"] == 0
    assert report["rejected"] == []
    assert report["warnings"] == []
    assert report["discrepancies"] == []
    assert report["ignored_columns"] == 0


# ---------------------------------------------------------------------------
# 3. Réimport à l'identique : unchanged, aucun doublon, ImportRun completed
# ---------------------------------------------------------------------------


def test_reimport_identique_unchanged_sans_doublon(database, capsys):
    csv_path = _write_csv(database.parent / "premier.csv", [_row()])
    code, _, _ = _import(capsys, 2025, [csv_path], apply=True)
    assert code == 0
    snapshot_before = _data_snapshot(database)
    counts_before = _counts(database)

    code, out, err = _import(capsys, 2025, [csv_path], apply=True)

    assert code == 0
    assert err == ""
    assert "inchangés=1" in out
    assert _data_snapshot(database) == snapshot_before
    counts_after = _counts(database)
    for table_name in DATA_TABLES:
        assert counts_after[table_name] == counts_before[table_name]
    assert counts_after["matches"] == 1
    assert counts_after["match_team_stats"] == 2
    assert counts_after["match_external_ids"] == 1
    assert counts_after["clubs"] == 2
    assert counts_after["club_external_ids"] == 2
    assert counts_after["club_competitions"] == 2
    assert counts_after["competitions"] == 1
    assert counts_after["seasons"] == 1
    assert counts_after["import_runs"] == 2

    runs = _import_runs(database)
    assert [run["status"] for run in runs] == ["completed", "completed"]
    second = runs[1]["report"]
    assert second["created"] == 0
    assert second["updated"] == 0
    assert second["unchanged"] == 1
    assert second["rows_read"] == 1
    assert second["rows_accepted"] == 1
    assert second["rows_rejected"] == 0


# ---------------------------------------------------------------------------
# 4. Champs verrouillés conservés (match et stats)
# ---------------------------------------------------------------------------


def test_champs_verrouilles_conserves_lors_du_reimport(database, capsys):
    csv_path = _write_csv(database.parent / "premier.csv", [_row()])
    code, _, _ = _import(capsys, 2025, [csv_path], apply=True)
    assert code == 0

    with _session_for(database) as session:
        match = session.scalars(sa.select(db.Match)).one()
        match.locked_fields = ["home_score"]
        home_id = match.home_club_id
        stats = session.scalars(
            sa.select(db.MatchTeamStats).where(
                db.MatchTeamStats.match_id == match.id,
                db.MatchTeamStats.club_id == home_id,
            )
        ).one()
        stats.locked_fields = ["shots"]
        session.commit()

    csv_v2 = _write_csv(
        database.parent / "premier_v2.csv",
        [
            _row(
                FTHG="3",
                FTAG="0",
                FTR="H",
                HTHG="2",
                HTAG="0",
                HTR="H",
                HS="20",
                HST="9",
                HF="15",
                HC="7",
                HY="4",
                HR="1",
                Referee="Second Referee",
            )
        ],
    )
    code, out, err = _import(capsys, 2025, [csv_v2], apply=True)

    assert code == 0
    assert err == ""
    assert "mis à jour=1" in out

    with _session_for(database) as session:
        match = session.scalars(sa.select(db.Match)).one()
        assert match.locked_fields == ["home_score"]
        assert match.home_score == 2  # verrouillé : reste 2
        assert match.away_score == 0  # non verrouillé : mis à jour
        assert match.home_ht_score == 2
        assert match.away_ht_score == 0
        assert match.extra == {"referee": "Second Referee"}
        assert match.status == "FINISHED"

        clubs = {club.name: club.id for club in session.scalars(sa.select(db.Club)).all()}
        stats = {
            row.club_id: row
            for row in session.scalars(sa.select(db.MatchTeamStats)).all()
        }
        home_stats = stats[clubs["Arsenal FC"]]
        away_stats = stats[clubs["Chelsea FC"]]
        assert home_stats.locked_fields == ["shots"]
        assert home_stats.shots == 12  # verrouillé : reste 12
        assert home_stats.shots_on_target == 9
        assert home_stats.fouls == 15
        assert home_stats.corners == 7
        assert home_stats.yellow_cards == 4
        assert home_stats.red_cards == 1
        assert (
            away_stats.shots,
            away_stats.shots_on_target,
            away_stats.fouls,
            away_stats.corners,
            away_stats.yellow_cards,
            away_stats.red_cards,
        ) == (8, 3, 12, 4, 3, 0)

    runs = _import_runs(database)
    assert len(runs) == 2
    report = runs[1]["report"]
    assert report["status"] == "completed"
    assert report["created"] == 0
    assert report["updated"] == 1
    assert report["unchanged"] == 0
    assert report["rows_accepted"] == 1


# ---------------------------------------------------------------------------
# 5. Valeur vide au réimport : n'efface jamais une valeur existante
# ---------------------------------------------------------------------------


def test_valeur_vide_au_reimport_n_efface_pas_l_existant(database, capsys):
    csv_path = _write_csv(database.parent / "premier.csv", [_row()])
    code, _, _ = _import(capsys, 2025, [csv_path], apply=True)
    assert code == 0

    csv_vide = _write_csv(
        database.parent / "premier_vide.csv",
        [
            _row(
                Time="",
                FTHG="",
                FTAG="",
                FTR="",
                HTHG="",
                HTAG="",
                HTR="",
                Referee="",
                HS="",
                HST="",
                HF="13",  # seule valeur non vide modifiée
                HC="",
                HY="",
                HR="",
                AS="",
                AST="",
                AF="",
                AC="",
                AY="",
                AR="",
            )
        ],
    )
    code, out, err = _import(capsys, 2025, [csv_vide], apply=True)

    assert code == 0
    assert err == ""
    assert "mis à jour=1" in out

    with _session_for(database) as session:
        match = session.scalars(sa.select(db.Match)).one()
        assert match.home_score == 2
        assert match.away_score == 1
        assert match.home_ht_score == 1
        assert match.away_ht_score == 0
        assert match.match_date == date(2025, 8, 16)
        assert _as_utc(match.kickoff_utc) == datetime(
            2025, 8, 16, 14, 0, tzinfo=timezone.utc
        )
        assert match.extra == {"referee": "Test Referee"}

        clubs = {club.name: club.id for club in session.scalars(sa.select(db.Club)).all()}
        stats = {
            row.club_id: row
            for row in session.scalars(sa.select(db.MatchTeamStats)).all()
        }
        home_stats = stats[clubs["Arsenal FC"]]
        away_stats = stats[clubs["Chelsea FC"]]
        assert (
            home_stats.shots,
            home_stats.shots_on_target,
            home_stats.fouls,
            home_stats.corners,
            home_stats.yellow_cards,
            home_stats.red_cards,
        ) == (12, 5, 13, 6, 2, 0)
        assert (
            away_stats.shots,
            away_stats.shots_on_target,
            away_stats.fouls,
            away_stats.corners,
            away_stats.yellow_cards,
            away_stats.red_cards,
        ) == (8, 3, 12, 4, 3, 0)

    report = _import_runs(database)[1]["report"]
    assert report["status"] == "completed"
    assert report["updated"] == 1
    assert report["created"] == 0
    assert report["unchanged"] == 0
    assert report["rows_accepted"] == 1
    assert report["rows_rejected"] == 0


# ---------------------------------------------------------------------------
# 6. Match manuel rattaché (même saison, mêmes clubs, même date UTC)
# ---------------------------------------------------------------------------


def _seed_manual_setup(database_path: Path) -> dict[str, int]:
    with _session_for(database_path) as session:
        competition = db.Competition(
            code="PL", name="Premier League", country="England"
        )
        session.add(competition)
        session.flush()
        season = db.Season(
            competition_id=competition.id, start_year=2025, label="2025-2026"
        )
        session.add(season)
        session.flush()
        arsenal = db.Club(name="Arsenal FC", country="England")
        chelsea = db.Club(name="Chelsea FC", country="England")
        session.add_all([arsenal, chelsea])
        session.commit()
        return {
            "competition_id": competition.id,
            "season_id": season.id,
            "home_id": arsenal.id,
            "away_id": chelsea.id,
        }


def test_match_manuel_rattache_seuls_les_champs_vides_remplis(database, capsys):
    setup = _seed_manual_setup(database)
    with _session_for(database) as session:
        manual = db.Match(
            season_id=setup["season_id"],
            home_club_id=setup["home_id"],
            away_club_id=setup["away_id"],
            match_date=date(2025, 8, 16),
            kickoff_utc=None,
            status="scheduled",
            home_score=1,
            away_score=None,
            home_ht_score=None,
            away_ht_score=None,
            extra={"referee": "Manual Referee"},
            source=None,
            locked_fields=[],
        )
        session.add(manual)
        session.flush()
        manual_id = manual.id
        session.add(
            db.MatchTeamStats(
                match_id=manual_id,
                club_id=setup["home_id"],
                shots=99,
                shots_on_target=None,
                fouls=None,
                corners=None,
                yellow_cards=None,
                red_cards=None,
                source="manual",
                extra={},
                locked_fields=[],
            )
        )
        session.commit()

    csv_path = _write_csv(database.parent / "rattachement.csv", [_row()])
    code, out, err = _import(capsys, 2025, [csv_path], apply=True)

    assert code == 0
    assert err == ""
    assert "mis à jour=1" in out

    with _session_for(database) as session:
        assert len(session.scalars(sa.select(db.Match)).all()) == 1
        match = session.get(db.Match, manual_id)
        assert match is not None
        assert match.status == "scheduled"  # valeur existante conservée
        assert match.home_score == 1  # valeur existante conservée
        assert match.away_score == 1  # champ vide rempli
        assert match.home_ht_score == 1
        assert match.away_ht_score == 0
        assert match.extra == {"referee": "Manual Referee"}
        assert match.source == PROVIDER  # source vide remplie
        assert match.match_date == date(2025, 8, 16)
        assert _as_utc(match.kickoff_utc) == datetime(
            2025, 8, 16, 14, 0, tzinfo=timezone.utc
        )

        external = session.scalars(sa.select(db.MatchExternalId)).one()
        assert external.match_id == manual_id
        assert external.provider == PROVIDER
        assert external.provider_id == "E0:2025-2026:Arsenal:Chelsea"

        stats = {
            row.club_id: row
            for row in session.scalars(sa.select(db.MatchTeamStats)).all()
        }
        assert set(stats) == {setup["home_id"], setup["away_id"]}
        home_stats = stats[setup["home_id"]]
        assert home_stats.shots == 99  # valeur existante conservée
        assert home_stats.shots_on_target == 5
        assert home_stats.fouls == 10
        assert home_stats.corners == 6
        assert home_stats.yellow_cards == 2
        assert home_stats.red_cards == 0
        assert home_stats.source == "manual"
        away_stats = stats[setup["away_id"]]
        assert (
            away_stats.shots,
            away_stats.shots_on_target,
            away_stats.fouls,
            away_stats.corners,
            away_stats.yellow_cards,
            away_stats.red_cards,
        ) == (8, 3, 12, 4, 3, 0)

    runs = _import_runs(database)
    assert len(runs) == 1
    report = runs[0]["report"]
    assert runs[0]["status"] == "completed"
    assert report["created"] == 0
    assert report["updated"] == 1
    assert report["unchanged"] == 0
    assert report["rows_accepted"] == 1
    assert report["rows_rejected"] == 0
    discrepancy_fields = {item["field"] for item in report["discrepancies"]}
    assert discrepancy_fields == {
        "status",
        "home_score",
        "referee",
        "domicile.shots",
    }
    for item in report["discrepancies"]:
        assert item["line"] == 2
        assert set(item) == {"line", "field", "existing", "incoming"}
    by_field = {item["field"]: item for item in report["discrepancies"]}
    assert by_field["status"]["existing"] == "scheduled"
    assert by_field["status"]["incoming"] == "FINISHED"
    assert by_field["home_score"]["existing"] == "1"
    assert by_field["home_score"]["incoming"] == "2"
    assert by_field["referee"]["existing"] == "Manual Referee"
    assert by_field["referee"]["incoming"] == "Test Referee"
    assert by_field["domicile.shots"]["existing"] == "99"
    assert by_field["domicile.shots"]["incoming"] == "12"
    warning_reasons = [item["reason"] for item in report["warnings"]]
    assert any("home_score" in reason for reason in warning_reasons)
    assert any("domicile.shots" in reason for reason in warning_reasons)
    assert all(item["line"] == 2 for item in report["warnings"])


# ---------------------------------------------------------------------------
# 7. Match manuel avec une autre date : ligne rejetée, rien d'écrit
# ---------------------------------------------------------------------------


def test_match_manuel_date_differente_rejete_et_run_failed(database, capsys):
    setup = _seed_manual_setup(database)
    with _session_for(database) as session:
        manual = db.Match(
            season_id=setup["season_id"],
            home_club_id=setup["home_id"],
            away_club_id=setup["away_id"],
            match_date=date(2025, 8, 23),
            status="scheduled",
            extra={},
            locked_fields=[],
        )
        session.add(manual)
        session.commit()
        manual_id = manual.id

    snapshot_before = _data_snapshot(database)
    csv_path = _write_csv(database.parent / "date_differente.csv", [_row()])
    code, out, err = _import(capsys, 2025, [csv_path], apply=True)

    assert code == 1
    assert _data_snapshot(database) == snapshot_before
    with _session_for(database) as session:
        match = session.get(db.Match, manual_id)
        assert match.match_date == date(2025, 8, 23)
        assert session.scalars(sa.select(db.MatchExternalId)).all() == []
        assert session.scalars(sa.select(db.MatchTeamStats)).all() == []

    runs = _import_runs(database)
    assert len(runs) == 1
    run = runs[0]
    assert run["status"] == "failed"
    assert run["rows_total"] == 1
    assert run["rows_rejected"] == 1
    report = run["report"]
    assert report["status"] == "failed"
    assert len(report["rejected"]) == 1
    assert report["rejected"][0]["line"] == 2
    assert "date différente" in report["rejected"][0]["reason"]
    assert "date différente du match existant" in report["rejected"][0]["reason"]
    assert "Lignes rejetées" in out


# ---------------------------------------------------------------------------
# 8. Rejet d'une ligne = fichier entier annulé ; autre fichier valide importé
# ---------------------------------------------------------------------------


def test_une_ligne_invalide_annule_tout_le_fichier(database, capsys):
    bad_csv = _write_csv(
        database.parent / "bad.csv",
        [
            _row(),
            _row(
                Date="17/08/2025",
                HomeTeam="Liverpool",
                AwayTeam="Tottenham",
                FTHG="-1",
            ),
        ],
    )
    code, out, err = _import(capsys, 2025, [bad_csv], apply=True)

    assert code == 1
    _assert_no_data_written(database)
    counts = _counts(database)
    assert counts["import_runs"] == 1

    runs = _import_runs(database)
    run = runs[0]
    assert run["status"] == "failed"
    assert run["rows_total"] == 2
    assert run["rows_rejected"] == 1
    report = run["report"]
    assert report["status"] == "failed"
    assert len(report["rejected"]) == 1
    assert report["rejected"][0]["line"] == 3
    assert "score invalide" in report["rejected"][0]["reason"]
    assert "Lignes rejetées" in out
    assert "score invalide" in out


def test_fichier_invalide_et_fichier_valide_dans_le_meme_appel(database, capsys):
    bad_csv = _write_csv(
        database.parent / "bad.csv",
        [
            _row(),
            _row(Date="17/08/2025", Div="XX"),
        ],
    )
    good_csv = _write_csv(
        database.parent / "good.csv",
        [
            _row(
                Date="16/08/2025",
                HomeTeam="Liverpool",
                AwayTeam="Tottenham",
            )
        ],
    )
    code, out, err = _import(capsys, 2025, [bad_csv, good_csv], apply=True)

    assert code == 1

    counts = _counts(database)
    assert counts["competitions"] == 1
    assert counts["seasons"] == 1
    assert counts["clubs"] == 2
    assert counts["club_external_ids"] == 2
    assert counts["club_competitions"] == 2
    assert counts["matches"] == 1
    assert counts["match_team_stats"] == 2
    assert counts["match_external_ids"] == 1
    assert counts["import_runs"] == 2

    with _session_for(database) as session:
        club_names = {club.name for club in session.scalars(sa.select(db.Club)).all()}
        assert club_names == {"Liverpool FC", "Tottenham Hotspur FC"}
        external = session.scalars(sa.select(db.MatchExternalId)).one()
        assert external.provider_id == "E0:2025-2026:Liverpool:Tottenham"
        assert (
            _match_by_provider_id(session, "E0:2025-2026:Liverpool:Tottenham")
            is not None
        )
        assert (
            session.scalars(
                sa.select(db.MatchExternalId).where(
                    db.MatchExternalId.provider_id == "E0:2025-2026:Arsenal:Chelsea"
                )
            ).all()
            == []
        )

    runs = _import_runs(database)
    assert [run["file_name"] for run in runs] == ["bad.csv", "good.csv"]
    assert [run["status"] for run in runs] == ["failed", "completed"]
    assert len(runs[0]["report"]["rejected"]) == 1
    assert "division inconnue" in runs[0]["report"]["rejected"][0]["reason"]
    assert runs[1]["report"]["created"] == 1
    assert runs[1]["report"]["rows_accepted"] == 1
    assert runs[1]["report"]["rows_rejected"] == 0


# ---------------------------------------------------------------------------
# 9. Conversions Europe/London -> UTC (été / hiver / bascule de jour)
# ---------------------------------------------------------------------------


def test_conversion_londres_utc_ete_hiver_et_bascule_de_jour(database, capsys):
    csv_path = _write_csv(
        database.parent / "timezones.csv",
        [
            _row(),  # 16/08/2025 15:00 BST -> 14:00 UTC
            _row(
                Date="10/01/2026",
                Time="15:00",
                HomeTeam="Liverpool",
                AwayTeam="Tottenham",
            ),  # hiver : 15:00 GMT -> 15:00 UTC
            _row(
                Date="16/08/2025",
                Time="00:30",
                HomeTeam="Newcastle",
                AwayTeam="Everton",
            ),  # 00:30 BST -> 23:30 UTC la veille
        ],
    )
    code, out, err = _import(capsys, 2025, [csv_path], apply=True)

    assert code == 0
    assert err == ""

    with _session_for(database) as session:
        assert len(session.scalars(sa.select(db.Match)).all()) == 3
        arsenal = _match_by_provider_id(session, "E0:2025-2026:Arsenal:Chelsea")
        assert _as_utc(arsenal.kickoff_utc) == datetime(
            2025, 8, 16, 14, 0, tzinfo=timezone.utc
        )
        assert arsenal.match_date == date(2025, 8, 16)

        hiver = _match_by_provider_id(session, "E0:2025-2026:Liverpool:Tottenham")
        assert _as_utc(hiver.kickoff_utc) == datetime(
            2026, 1, 10, 15, 0, tzinfo=timezone.utc
        )
        assert hiver.match_date == date(2026, 1, 10)

        tardif = _match_by_provider_id(session, "E0:2025-2026:Newcastle:Everton")
        assert _as_utc(tardif.kickoff_utc) == datetime(
            2025, 8, 15, 23, 30, tzinfo=timezone.utc
        )
        assert tardif.match_date == date(2025, 8, 15)

    report = _import_runs(database)[0]["report"]
    assert report["status"] == "completed"
    assert report["created"] == 3
    assert report["rows_accepted"] == 3
    assert report["rows_rejected"] == 0


# ---------------------------------------------------------------------------
# 10. Heure absente : kickoff_utc NULL et match_date = date CSV
# ---------------------------------------------------------------------------


def test_heure_absente_kickoff_null_et_date_csv(database, capsys):
    csv_path = _write_csv(
        database.parent / "sans_heure.csv", [_row(Time="")]
    )
    code, out, err = _import(capsys, 2025, [csv_path], apply=True)

    assert code == 0
    assert err == ""
    with _session_for(database) as session:
        match = session.scalars(sa.select(db.Match)).one()
        assert match.kickoff_utc is None
        assert match.match_date == date(2025, 8, 16)
        assert match.status == "FINISHED"
        assert match.source == PROVIDER
        external = session.scalars(sa.select(db.MatchExternalId)).one()
        assert external.provider_id == "E0:2025-2026:Arsenal:Chelsea"

    report = _import_runs(database)[0]["report"]
    assert report["status"] == "completed"
    assert report["created"] == 1
    assert report["rows_accepted"] == 1
    assert report["rows_rejected"] == 0
    assert report["rejected"] == []


# ---------------------------------------------------------------------------
# 11. Corrections : ligne du ticket + kickoff corrigé verrouillé
# ---------------------------------------------------------------------------


def test_corrections_csv_contient_la_ligne_exacte_du_ticket():
    corrections_path = ROOT / "importers" / "corrections.csv"
    raw_text = corrections_path.read_text(encoding="utf-8-sig")
    lines = raw_text.splitlines()
    assert lines[0] == "provider_id,field,value,reason"
    expected_line = (
        "F1:2025-2026:Marseille:Paris SG,kickoff_utc,"
        "2025-09-22T18:00:00Z,Match reporté au 22/09 à 20h00 heure de Paris"
    )
    assert expected_line in lines

    parsed = list(csv.reader(io.StringIO(raw_text)))
    assert parsed[0] == ["provider_id", "field", "value", "reason"]
    assert parsed[1] == [
        "F1:2025-2026:Marseille:Paris SG",
        "kickoff_utc",
        "2025-09-22T18:00:00Z",
        "Match reporté au 22/09 à 20h00 heure de Paris",
    ]


def test_correction_kickoff_marseille_psg_verrouille_et_resiste_au_reimport(
    database, capsys
):
    corrections_path = ROOT / "importers" / "corrections.csv"
    corrections_before = (
        corrections_path.read_bytes(),
        corrections_path.stat().st_mtime_ns,
    )
    csv_path = _write_csv(
        database.parent / "f1_marseille_psg.csv",
        [
            _row(
                Div="F1",
                Date="21/09/2025",
                Time="20:00",
                HomeTeam="Marseille",
                AwayTeam="Paris SG",
                FTHG="1",
                FTAG="2",
                FTR="A",
                HTHG="0",
                HTAG="1",
                HTR="A",
                Referee="Test Referee",
            )
        ],
    )
    code, out, err = _import(capsys, 2025, [csv_path], apply=True)

    assert code == 0
    assert err == ""
    with _session_for(database) as session:
        competition = session.scalars(sa.select(db.Competition)).one()
        assert competition.code == "FL1"
        assert competition.name == "Ligue 1"
        assert competition.country == "France"
        season = session.scalars(sa.select(db.Season)).one()
        assert season.start_year == 2025
        assert season.label == "2025/2026"
        clubs = {club.name for club in session.scalars(sa.select(db.Club)).all()}
        assert clubs == {"Olympique de Marseille", "Paris Saint-Germain FC"}

        match = _match_by_provider_id(
            session, "F1:2025-2026:Marseille:Paris SG"
        )
        assert _as_utc(match.kickoff_utc) == datetime(
            2025, 9, 22, 18, 0, tzinfo=timezone.utc
        )
        assert match.match_date == date(2025, 9, 22)
        assert match.locked_fields == ["kickoff_utc"]
        assert match.extra == {"referee": "Test Referee"}
        assert match.home_score == 1
        assert match.away_score == 2

    first_report = _import_runs(database)[0]["report"]
    assert first_report["created"] == 1
    assert first_report["rows_rejected"] == 0

    # Réimport avec une autre heure CSV : le kickoff corrigé ne bouge pas.
    csv_reimport = _write_csv(
        database.parent / "f1_marseille_psg_reimport.csv",
        [
            _row(
                Div="F1",
                Date="21/09/2025",
                Time="15:00",
                HomeTeam="Marseille",
                AwayTeam="Paris SG",
                FTHG="1",
                FTAG="2",
                FTR="A",
                HTHG="0",
                HTAG="1",
                HTR="A",
                Referee="Test Referee",
            )
        ],
    )
    code, out, err = _import(capsys, 2025, [csv_reimport], apply=True)

    assert code == 0
    assert err == ""
    with _session_for(database) as session:
        assert len(session.scalars(sa.select(db.Match)).all()) == 1
        match = _match_by_provider_id(
            session, "F1:2025-2026:Marseille:Paris SG"
        )
        assert _as_utc(match.kickoff_utc) == datetime(
            2025, 9, 22, 18, 0, tzinfo=timezone.utc
        )
        assert match.match_date == date(2025, 9, 22)
        assert "kickoff_utc" in match.locked_fields

    runs = _import_runs(database)
    assert [run["status"] for run in runs] == ["completed", "completed"]
    second_report = runs[1]["report"]
    assert second_report["created"] == 0
    assert second_report["updated"] == 0
    assert second_report["unchanged"] == 1
    assert second_report["rows_accepted"] == 1
    assert (
        corrections_path.read_bytes(),
        corrections_path.stat().st_mtime_ns,
    ) == corrections_before


# ---------------------------------------------------------------------------
# 12. DATABASE_URL : hôte distant refusé, absente refusée, cible décrite
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "remote_url",
    [
        "postgresql://user:secret@db.example.com:5432/pitchside",
        "postgres://user:secret@db.example.com:5432/pitchside",
    ],
)
def test_hote_distant_refuse_sans_connexion_ni_fuite(
    database, capsys, monkeypatch, remote_url
):
    csv_path = _write_csv(database.parent / "simple.csv", [_row()])
    before = _counts(database)
    calls = []

    def bomb(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("connexion inattendue vers la base")

    monkeypatch.setattr(football_data_uk, "create_engine", bomb)
    monkeypatch.setenv("DATABASE_URL", remote_url)

    capsys.readouterr()
    code = import_matches.main(
        ["--season", "2025", "--file", str(csv_path), "--apply"]
    )
    captured = capsys.readouterr()
    text = captured.out + captured.err

    assert code != 0
    assert code == 1
    assert calls == []
    assert "secret" not in text
    assert remote_url not in text
    assert "postgresql://" not in text
    assert "postgres://" not in text
    assert "db.example.com" in text
    assert "pitchside" in text
    assert "refusée" in text
    assert _counts(database) == before
    assert _import_runs(database) == []


def test_database_url_absente_refusee_sans_repli(tmp_path, capsys, monkeypatch):
    database_path = tmp_path / "pitchside_absente.db"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", _sqlite_url(database_path))
    db.dispose_engine()
    db.init_db()
    db.dispose_engine()
    csv_path = _write_csv(tmp_path / "simple.csv", [_row()])
    before = _counts(database_path)

    calls = []

    def bomb(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("connexion inattendue vers la base")

    monkeypatch.setattr(football_data_uk, "create_engine", bomb)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    capsys.readouterr()
    code = import_matches.main(
        ["--season", "2025", "--file", str(csv_path), "--apply"]
    )
    captured = capsys.readouterr()
    text = captured.out + captured.err

    assert code != 0
    assert calls == []
    assert "DATABASE_URL" in text
    assert "absente" in text
    assert "Base de données :" not in captured.out
    assert "dev.db" not in text
    assert _counts(database_path) == before
    assert _import_runs(database_path) == []


def test_validate_database_url_et_description_sans_mot_de_passe():
    local_url = "postgresql+psycopg://user:secret@localhost:5432/pitchside"
    assert football_data_uk.validate_database_url(local_url) == local_url
    local_ip = "postgresql+psycopg://user:secret@127.0.0.1:5432/pitchside"
    assert football_data_uk.validate_database_url(local_ip) == local_ip
    assert football_data_uk.validate_database_url("sqlite:///base.db") == (
        "sqlite:///base.db"
    )
    description = football_data_uk.describe_database_target(local_url)
    assert "localhost" in description
    assert "pitchside" in description
    assert "secret" not in description
    assert "user" not in description
    assert "postgresql://" not in description

    remote_url = "postgresql://user:secret@db.example.com:5432/pitchside"
    with pytest.raises(football_data_uk.ImporterError) as excinfo:
        football_data_uk.validate_database_url(remote_url)
    message = str(excinfo.value)
    assert "secret" not in message
    assert remote_url not in message
    assert "postgresql://" not in message
    assert "db.example.com" in message
    assert "pitchside" in message


def test_sortie_sqlite_affiche_hote_et_base_sans_url(database, capsys):
    csv_path = _write_csv(database.parent / "simple.csv", [_row()])
    code, out, err = _import(capsys, 2025, [csv_path], apply=False)

    assert code == 0
    assert err == ""
    assert "Base de données : SQLite (hôte local, base : " in out
    assert database.name in out
    assert "sqlite:///" not in out


# ---------------------------------------------------------------------------
# 13. Colonnes hors liste blanche ignorées, aucune donnée de cotes stockée
# ---------------------------------------------------------------------------


def test_colonnes_hors_liste_ignorees_et_aucune_cote_stockee(database, capsys):
    assert football_data_uk.ALLOWED_COLUMNS == frozenset(ALLOWED_COLUMNS)
    assert len(ALLOWED_COLUMNS) == 24

    extra_columns = [
        "B365H",
        "B365D",
        "B365A",
        "PSH",
        "PSD",
        "PSA",
        "PSCH",
        "PSCD",
        "PSCA",
        "AvgH",
        "AvgD",
        "AvgA",
        "MaxH",
        "MaxD",
        "MaxA",
        "Attendance",
    ]
    extra_values = {
        "B365H": "9.87",
        "B365D": "8.76",
        "B365A": "7.65",
        "PSH": "6.54",
        "PSD": "5.43",
        "PSA": "4.32",
        "PSCH": "3.21",
        "PSCD": "2.19",
        "PSCA": "1.98",
        "AvgH": "9.11",
        "AvgD": "8.22",
        "AvgA": "7.33",
        "MaxH": "6.44",
        "MaxD": "5.55",
        "MaxA": "4.66",
        "Attendance": "54321",
    }
    columns = list(ALLOWED_COLUMNS) + extra_columns
    csv_path = _write_csv(
        database.parent / "avec_cotes.csv",
        [_row(**extra_values)],
        columns=columns,
    )
    code, out, err = _import(capsys, 2025, [csv_path], apply=True)

    assert code == 0
    assert err == ""
    report = _import_runs(database)[0]["report"]
    assert report["status"] == "completed"
    assert report["created"] == 1
    assert report["ignored_columns"] == len(extra_columns)
    assert "Colonnes ignorées" in out
    # Aucun nom de colonne ignorée n'apparaît dans la sortie console ni dans le rapport JSON.
    for column in extra_columns:
        assert column not in out
        assert column not in json.dumps(report)

    forbidden_decimals = {
        Decimal(value) for value in extra_values.values()
    }
    engine = sa.create_engine(_sqlite_url(database))
    try:
        inspector = sa.inspect(engine)
        table_names = set(inspector.get_table_names()) - {"sqlite_sequence"}
        assert table_names == EXPECTED_DB_TABLES
        for table_name in table_names:
            assert BETTING_PATTERN.search(table_name) is None, table_name
            for column in inspector.get_columns(table_name):
                assert BETTING_PATTERN.search(column["name"]) is None, (
                    f"{table_name}.{column['name']}"
                )
        # Toutes les tables (données + import_runs/report) sont inspectées
        # cellule par cellule : une cote stockée en nombre, en texte ou dans
        # un JSON est toujours détectée, sans faux positif sur un horodatage.
        findings = _scan_engine_for_value(engine, forbidden_decimals)
        assert findings == []
        with engine.connect() as connection:
            all_cell_texts = []
            for table_name in sorted(table_names):
                rows = connection.execute(
                    sa.text(f'SELECT * FROM "{table_name}"')
                ).mappings().all()
                for row in rows:
                    for cell in row.values():
                        all_cell_texts.append(str(cell))
    finally:
        engine.dispose()
    assert not _contains_forbidden_value(report, forbidden_decimals)
    assert "B365H" not in json.dumps(report)
    assert all("B365H" not in text for text in all_cell_texts)

    with _session_for(database) as session:
        match = session.scalars(sa.select(db.Match)).one()
        assert match.extra == {"referee": "Test Referee"}
        for stats in session.scalars(sa.select(db.MatchTeamStats)).all():
            assert stats.extra == {}
        assert session.scalars(sa.select(db.MatchExternalId)).one().provider_id == (
            "E0:2025-2026:Arsenal:Chelsea"
        )


def test_detection_cote_deterministe_sans_faux_positif_horodatage():
    forbidden = {
        Decimal(value)
        for value in ("9.87", "8.76", "7.65", "6.54", "5.43", "4.32", "5.55", "54321")
    }
    # Cause de l'échec intermittent historique : la sous-chaîne brute "5.55"
    # apparaît dans un horodatage dont les secondes valent 15 et dont les
    # microsecondes commencent par 55 ("...:15.55...").
    timestamp = "2025-08-16 14:00:15.553000"
    assert "5.55" in timestamp
    assert not _contains_forbidden_value(timestamp, forbidden)
    assert not _contains_forbidden_value(
        datetime(2025, 8, 16, 14, 0, 5, 550000), forbidden
    )
    assert not _contains_forbidden_value("15.55", forbidden)
    assert not _contains_forbidden_value(15.55, forbidden)
    assert not _contains_forbidden_value(
        {"started_at": timestamp, "count": 15.55, "sha": "abc123"}, forbidden
    )
    # Un jeton numérique noyé dans une chaîne hexadécimale n'est pas une cote.
    assert not _contains_forbidden_value("ab54321cd", forbidden)

    # Une cote réelle reste toujours détectée, nombre, texte ou JSON.
    assert _contains_forbidden_value(5.55, forbidden)
    assert _contains_forbidden_value("5.55", forbidden)
    assert _contains_forbidden_value("cote=5.55", forbidden)
    assert _contains_forbidden_value({"x": 5.55}, forbidden)
    assert _contains_forbidden_value({"x": "5.55"}, forbidden)
    assert _contains_forbidden_value([{"odds": ["5.55"]}], forbidden)
    assert _contains_forbidden_value(json.dumps({"x": 5.55}), forbidden)
    assert _contains_forbidden_value(54321, forbidden)
    assert _contains_forbidden_value("54321", forbidden)

    # Auto-vérification du scanneur sur une table arbitraire : toute colonne
    # contenant une cote (REAL, TEXT, JSON texte) est trouvée.
    engine = sa.create_engine("sqlite:///:memory:")
    try:
        with engine.begin() as connection:
            connection.execute(
                sa.text(
                    "CREATE TABLE arbitrary ("
                    "id INTEGER PRIMARY KEY, note TEXT, amount REAL, payload TEXT)"
                )
            )
            connection.execute(
                sa.text(
                    "INSERT INTO arbitrary VALUES "
                    "(1, 'ok', 5.55, '{\"ok\": true}'),"
                    "(2, 'cote=5.55', NULL, '{\"ok\": true}'),"
                    "(3, 'ok', NULL, '{\"x\": 5.55}'),"
                    "(4, :ts, NULL, '{\"ok\": true}')"
                ),
                {"ts": timestamp},
            )
        findings = _scan_engine_for_value(
            engine, {Decimal("5.55")}
        )
        assert {column for _table, column, _cell in findings} == {
            "note",
            "amount",
            "payload",
        }
        assert len(findings) == 3
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# 14. Autres contrôles : rejets, doublons, conflits, avertissements, formats
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "overrides,expected_reason",
    [
        ({"AwayTeam": "Arsenal"}, "clubs identiques"),
        ({"FTR": "A"}, "FTR incohérent"),
        ({"FTR": "X"}, "FTR invalide"),
        ({"HTR": "D"}, "HTR incohérent"),
        ({"HTR": "Z"}, "HTR invalide"),
        ({"HTHG": "3"}, "mi-temps supérieure au score final"),
        ({"HTHG": "0", "HTAG": "2", "HTR": "A"}, "mi-temps supérieure au score final"),
        ({"FTHG": "-1"}, "score invalide"),
        ({"FTAG": "-1"}, "score invalide"),
        ({"HTHG": "-1"}, "score invalide"),
        ({"FTHG": "2.5"}, "score invalide"),
        ({"FTHG": "abc"}, "score invalide"),
        ({"HS": "-1"}, "statistique invalide"),
        ({"AST": "x"}, "statistique invalide"),
        ({"Div": "XX"}, "division inconnue"),
        ({"Div": ""}, "division inconnue"),
        ({"Date": "2025-08-16"}, "date invalide"),
        ({"Date": "31/02/2025"}, "date invalide"),
        ({"Date": "16/08/2024"}, "date hors saison"),
        ({"Time": "25:00"}, "heure invalide"),
        ({"Time": "15h00"}, "heure invalide"),
        ({"HomeTeam": "Club Inexistant"}, "club introuvable dans le mapping"),
    ],
)
def test_lignes_invalides_rejetees_avec_motif_et_aucune_ecriture(
    database, capsys, overrides, expected_reason
):
    csv_path = _write_csv(database.parent / "invalide.csv", [_row(**overrides)])
    code, out, err = _import(capsys, 2025, [csv_path], apply=True)

    assert code == 1
    _assert_no_data_written(database)
    counts = _counts(database)
    assert counts["import_runs"] == 1
    runs = _import_runs(database)
    run = runs[0]
    assert run["status"] == "failed"
    assert run["rows_total"] == 1
    assert run["rows_rejected"] == 1
    report = run["report"]
    assert report["status"] == "failed"
    assert len(report["rejected"]) == 1
    assert report["rejected"][0]["line"] == 2
    assert expected_reason in report["rejected"][0]["reason"]
    assert expected_reason in out


def test_affiche_en_double_rejetee_et_fichier_annule(database, capsys):
    csv_path = _write_csv(
        database.parent / "double.csv",
        [_row(), _row()],
    )
    code, out, err = _import(capsys, 2025, [csv_path], apply=True)

    assert code == 1
    _assert_no_data_written(database)
    counts = _counts(database)
    assert counts["import_runs"] == 1
    run = _import_runs(database)[0]
    assert run["status"] == "failed"
    assert run["rows_total"] == 2
    assert run["rows_rejected"] == 1
    report = run["report"]
    assert report["rows_rejected"] == 1
    assert len(report["rejected"]) == 1
    assert report["rejected"][0]["line"] == 3
    assert "affiche en double" in report["rejected"][0]["reason"]


def test_club_jouant_deux_fois_le_meme_jour_rejete(database, capsys):
    csv_path = _write_csv(
        database.parent / "conflit_jour.csv",
        [
            _row(),
            _row(AwayTeam="Liverpool"),
        ],
    )
    code, out, err = _import(capsys, 2025, [csv_path], apply=True)

    assert code == 1
    _assert_no_data_written(database)
    counts = _counts(database)
    assert counts["import_runs"] == 1
    run = _import_runs(database)[0]
    assert run["status"] == "failed"
    assert run["rows_total"] == 2
    assert run["rows_rejected"] == 1
    report = run["report"]
    assert len(report["rejected"]) == 1
    assert report["rejected"][0]["line"] == 3
    assert "club jouant deux fois le même jour" in report["rejected"][0]["reason"]
    assert "club jouant deux fois le même jour" in out


def test_avertissements_heure_et_tirs_cadres_non_bloquants(database, capsys):
    csv_path = _write_csv(
        database.parent / "avertissements.csv",
        [_row(Time="10:00", HS="5", HST="8", AS="8", AST="3")],
    )
    code, out, err = _import(capsys, 2025, [csv_path], apply=True)

    assert code == 0
    assert err == ""
    assert "Avertissements" in out
    runs = _import_runs(database)
    assert len(runs) == 1
    run = runs[0]
    assert run["status"] == "completed"
    report = run["report"]
    assert report["status"] == "completed"
    assert report["created"] == 1
    assert report["rows_accepted"] == 1
    assert report["rows_rejected"] == 0
    assert report["rejected"] == []
    reasons = [item["reason"] for item in report["warnings"]]
    assert "heure hors plage autorisée" in reasons
    assert "tirs cadrés supérieurs aux tirs" in reasons
    assert len(reasons) == 2
    assert all(item["line"] == 2 for item in report["warnings"])

    with _session_for(database) as session:
        clubs = {club.name: club.id for club in session.scalars(sa.select(db.Club)).all()}
        match = session.scalars(sa.select(db.Match)).one()
        assert _as_utc(match.kickoff_utc) == datetime(
            2025, 8, 16, 9, 0, tzinfo=timezone.utc
        )
        assert match.match_date == date(2025, 8, 16)
        stats = session.scalars(
            sa.select(db.MatchTeamStats).where(
                db.MatchTeamStats.club_id == clubs["Arsenal FC"]
            )
        ).one()
        assert stats.shots == 5
        assert stats.shots_on_target == 8


def test_dates_jj_mm_aaaa_lignes_vides_et_bom(database, capsys):
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(ALLOWED_COLUMNS)
    row = _row()
    writer.writerow([row[column] for column in ALLOWED_COLUMNS])
    header_line, data_line = buffer.getvalue().splitlines()
    content = "\ufeff" + "\n".join([header_line, "", data_line, "", ""]) + "\n"
    csv_path = database.parent / "bom_et_lignes_vides.csv"
    csv_path.write_bytes(content.encode("utf-8"))
    assert csv_path.read_bytes().startswith(b"\xef\xbb\xbf")

    code, out, err = _import(capsys, 2025, [csv_path], apply=True)

    assert code == 0
    assert err == ""
    report = _import_runs(database)[0]["report"]
    assert report["status"] == "completed"
    assert report["rows_read"] == 1
    assert report["rows_accepted"] == 1
    assert report["rows_rejected"] == 0
    assert report["created"] == 1
    assert report["sha256"] == hashlib.sha256(csv_path.read_bytes()).hexdigest()

    with _session_for(database) as session:
        match = _match_by_provider_id(session, "E0:2025-2026:Arsenal:Chelsea")
        assert match is not None
        assert match.match_date == date(2025, 8, 16)
        assert _as_utc(match.kickoff_utc) == datetime(
            2025, 8, 16, 14, 0, tzinfo=timezone.utc
        )


# ---------------------------------------------------------------------------
# 15. importers/club_mapping.csv : 96 lignes, unicité, lecture seule
# ---------------------------------------------------------------------------


def test_club_mapping_contient_96_lignes_uniques_et_coherentes():
    mapping_path = ROOT / "importers" / "club_mapping.csv"
    raw_bytes = mapping_path.read_bytes()
    text = raw_bytes.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == ["div", "source_name", "club_name", "country"]
    data = [row for row in rows[1:] if any(cell.strip() for cell in row)]
    assert len(data) == 96
    for row in data:
        assert len(row) == 4, row
        assert all(cell.strip() == cell and cell.strip() for cell in row), row

    source_names = [row[1] for row in data]
    assert len(set(source_names)) == 96
    keys = {(row[0], row[1]) for row in data}
    assert len(keys) == 96
    club_names = [row[2] for row in data]
    assert len(set(club_names)) == 96

    div_counts: dict[str, int] = {}
    for row in data:
        div_counts[row[0]] = div_counts.get(row[0], 0) + 1
    assert div_counts == {"E0": 20, "SP1": 20, "D1": 18, "I1": 20, "F1": 18}

    expected_countries = {
        "E0": {"England"},
        "SP1": {"Spain"},
        "D1": {"Germany"},
        "I1": {"Italy"},
        "F1": {"France", "Monaco"},
    }
    for div, _source_name, _club_name, country in data:
        assert country in expected_countries[div], (div, country)

    index = football_data_uk._load_club_mapping(mapping_path)
    assert len(index) == 96
    assert set(index.keys()) == keys
    for key, entries in index.items():
        assert len(entries) == 1, key
    assert index[("E0", "Arsenal")] == [("Arsenal FC", "England")]
    assert index[("F1", "Marseille")] == [("Olympique de Marseille", "France")]
    assert index[("F1", "Paris SG")] == [("Paris Saint-Germain FC", "France")]


def test_club_mapping_et_corrections_non_modifies_par_l_import(database, capsys):
    mapping_path = ROOT / "importers" / "club_mapping.csv"
    corrections_path = ROOT / "importers" / "corrections.csv"
    mapping_before = (
        mapping_path.read_bytes(),
        mapping_path.stat().st_mtime_ns,
    )
    corrections_before = (
        corrections_path.read_bytes(),
        corrections_path.stat().st_mtime_ns,
    )
    csv_path = _write_csv(database.parent / "simple.csv", [_row()])
    code, _, _ = _import(capsys, 2025, [csv_path], apply=True)
    assert code == 0
    assert (
        mapping_path.read_bytes(),
        mapping_path.stat().st_mtime_ns,
    ) == mapping_before
    assert (
        corrections_path.read_bytes(),
        corrections_path.stat().st_mtime_ns,
    ) == corrections_before


# ---------------------------------------------------------------------------
# 16. L'importeur n'appelle ni init_db/create_all, et refuse un schéma absent
# ---------------------------------------------------------------------------


def test_importeur_n_appelle_pas_init_db_ni_le_moteur_db(database, capsys, monkeypatch):
    csv_path = _write_csv(database.parent / "simple.csv", [_row()])

    def bomb(*args, **kwargs):
        raise AssertionError("l'importeur ne doit pas utiliser init_db/db.get_engine")

    monkeypatch.setattr(db, "init_db", bomb)
    monkeypatch.setattr(db, "get_engine", bomb)
    monkeypatch.setattr(db, "_create_engine_from_env", bomb)

    code, out, err = _import(capsys, 2025, [csv_path], apply=True)

    assert code == 0
    assert err == ""
    with _session_for(database) as session:
        assert len(session.scalars(sa.select(db.Match)).all()) == 1


def test_schema_absent_refuse_sans_creer_de_tables(tmp_path, monkeypatch, capsys):
    empty_database = tmp_path / "empty.db"
    url = _sqlite_url(empty_database)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", url)
    csv_path = _write_csv(tmp_path / "simple.csv", [_row()])

    capsys.readouterr()
    code = import_matches.main(
        ["--season", "2025", "--file", str(csv_path), "--apply"]
    )
    captured = capsys.readouterr()
    text = captured.out + captured.err

    assert code == 1
    assert "Schéma incomplet" in text
    assert "tables manquantes" in text
    assert "migrations Alembic" in text

    engine = sa.create_engine(url)
    try:
        assert set(sa.inspect(engine).get_table_names()) == set()
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# 17. Revue : résolution clubs par ClubExternalId, club ambigu, simulation
#     sur hôte distant, rattachement verrouillé, échec import_runs, correction
# ---------------------------------------------------------------------------


def test_club_external_id_prioritaire_sur_le_mapping(database, capsys):
    with _session_for(database) as session:
        custom = db.Club(
            name="Custom Arsenal",
            country="Customland",
            data_complete=False,
            source="manual",
            extra={},
            locked_fields=[],
        )
        session.add(custom)
        session.flush()
        custom_id = custom.id
        session.add(
            db.ClubExternalId(
                club_id=custom_id, provider=PROVIDER, provider_id="Arsenal"
            )
        )
        session.commit()

    csv_path = _write_csv(database.parent / "externe.csv", [_row()])
    code, out, err = _import(capsys, 2025, [csv_path], apply=True)

    assert code == 0
    assert err == ""
    with _session_for(database) as session:
        clubs = {club.name: club for club in session.scalars(sa.select(db.Club)).all()}
        assert set(clubs) == {"Custom Arsenal", "Chelsea FC"}
        assert "Arsenal FC" not in clubs
        assert clubs["Custom Arsenal"].id == custom_id
        assert clubs["Custom Arsenal"].country == "Customland"
        assert clubs["Custom Arsenal"].source == "manual"

        external_ids = sorted(
            (x.club_id, x.provider, x.provider_id)
            for x in session.scalars(sa.select(db.ClubExternalId)).all()
        )
        assert external_ids == sorted(
            [
                (custom_id, PROVIDER, "Arsenal"),
                (clubs["Chelsea FC"].id, PROVIDER, "Chelsea"),
            ]
        )
        competitions = sorted(
            (x.club_id, x.competition_code)
            for x in session.scalars(sa.select(db.ClubCompetition)).all()
        )
        assert competitions == sorted(
            [(custom_id, "PL"), (clubs["Chelsea FC"].id, "PL")]
        )

        match = session.scalars(sa.select(db.Match)).one()
        assert match.home_club_id == custom_id
        assert match.away_club_id == clubs["Chelsea FC"].id
        assert match.home_score == 2
        assert match.away_score == 1

    report = _import_runs(database)[0]["report"]
    assert report["status"] == "completed"
    assert report["created"] == 1
    assert report["rows_rejected"] == 0


def test_club_ambigu_rejete_et_fichier_entierement_annule(database, capsys):
    with _session_for(database) as session:
        session.add_all(
            [
                db.Club(name="Arsenal FC", country="England"),
                db.Club(name="Arsenal FC", country="England"),
            ]
        )
        session.commit()

    snapshot_before = _data_snapshot(database)
    csv_path = _write_csv(database.parent / "ambigu.csv", [_row()])
    code, out, err = _import(capsys, 2025, [csv_path], apply=True)

    assert code == 1
    assert _data_snapshot(database) == snapshot_before
    counts = _counts(database)
    assert counts["clubs"] == 2
    assert counts["club_external_ids"] == 0
    assert counts["club_competitions"] == 0
    assert counts["competitions"] == 0
    assert counts["seasons"] == 0
    assert counts["matches"] == 0
    assert counts["match_team_stats"] == 0
    assert counts["match_external_ids"] == 0
    assert counts["import_runs"] == 1

    runs = _import_runs(database)
    run = runs[0]
    assert run["status"] == "failed"
    assert run["rows_total"] == 1
    assert run["rows_rejected"] == 1
    report = run["report"]
    assert report["status"] == "failed"
    assert len(report["rejected"]) == 1
    assert report["rejected"][0]["line"] == 2
    assert "club ambigu" in report["rejected"][0]["reason"]
    assert "club ambigu" in out


@pytest.mark.parametrize(
    "remote_url",
    [
        "postgresql://user:secret@db.example.com:5432/pitchside",
        "postgres://user:secret@db.example.com:5432/pitchside",
    ],
)
def test_hote_distant_refuse_aussi_en_simulation(
    database, capsys, monkeypatch, remote_url
):
    csv_path = _write_csv(database.parent / "simple.csv", [_row()])
    before = _counts(database)
    calls = []

    def bomb(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("connexion inattendue vers la base")

    monkeypatch.setattr(football_data_uk, "create_engine", bomb)
    monkeypatch.setenv("DATABASE_URL", remote_url)

    capsys.readouterr()
    code = import_matches.main(["--season", "2025", "--file", str(csv_path)])
    captured = capsys.readouterr()
    text = captured.out + captured.err

    assert code == 1
    assert calls == []
    assert "secret" not in text
    assert remote_url not in text
    assert "postgresql://" not in text
    assert "postgres://" not in text
    assert "db.example.com" in text
    assert "pitchside" in text
    assert _counts(database) == before
    assert _import_runs(database) == []
    assert "Mode :" not in captured.out


def test_rattachement_conserve_les_champs_verrouilles_et_signale_les_ecarts(
    database, capsys
):
    setup = _seed_manual_setup(database)
    with _session_for(database) as session:
        manual = db.Match(
            season_id=setup["season_id"],
            home_club_id=setup["home_id"],
            away_club_id=setup["away_id"],
            match_date=date(2025, 8, 16),
            kickoff_utc=datetime(2025, 8, 16, 12, 0, tzinfo=timezone.utc),
            status="scheduled",
            home_score=1,
            away_score=3,
            home_ht_score=None,
            away_ht_score=None,
            extra={"referee": "Manual Referee"},
            source=None,
            locked_fields=[
                "kickoff_utc",
                "status",
                "home_score",
                "away_score",
                "referee",
            ],
        )
        session.add(manual)
        session.flush()
        manual_id = manual.id
        session.add(
            db.MatchTeamStats(
                match_id=manual_id,
                club_id=setup["home_id"],
                shots=99,
                shots_on_target=None,
                fouls=None,
                corners=None,
                yellow_cards=None,
                red_cards=None,
                source="manual",
                extra={},
                locked_fields=["shots"],
            )
        )
        session.commit()

    csv_path = _write_csv(database.parent / "rattachement_verrouille.csv", [_row()])
    code, out, err = _import(capsys, 2025, [csv_path], apply=True)

    assert code == 0
    assert err == ""
    with _session_for(database) as session:
        assert len(session.scalars(sa.select(db.Match)).all()) == 1
        match = session.get(db.Match, manual_id)
        assert match is not None
        assert _as_utc(match.kickoff_utc) == datetime(
            2025, 8, 16, 12, 0, tzinfo=timezone.utc
        )
        assert match.status == "scheduled"
        assert match.home_score == 1
        assert match.away_score == 3
        assert match.extra == {"referee": "Manual Referee"}
        assert match.locked_fields == [
            "kickoff_utc",
            "status",
            "home_score",
            "away_score",
            "referee",
        ]
        # Champs non verrouillés et initialement vides : remplis.
        assert match.home_ht_score == 1
        assert match.away_ht_score == 0
        assert match.source == PROVIDER
        assert match.match_date == date(2025, 8, 16)

        external = session.scalars(sa.select(db.MatchExternalId)).one()
        assert external.match_id == manual_id
        assert external.provider_id == "E0:2025-2026:Arsenal:Chelsea"

        stats = {
            row.club_id: row
            for row in session.scalars(sa.select(db.MatchTeamStats)).all()
        }
        assert set(stats) == {setup["home_id"], setup["away_id"]}
        home_stats = stats[setup["home_id"]]
        assert home_stats.locked_fields == ["shots"]
        assert home_stats.shots == 99  # verrouillé : conservé
        assert home_stats.shots_on_target == 5
        assert home_stats.fouls == 10
        assert home_stats.corners == 6
        assert home_stats.yellow_cards == 2
        assert home_stats.red_cards == 0
        away_stats = stats[setup["away_id"]]
        assert (
            away_stats.shots,
            away_stats.shots_on_target,
            away_stats.fouls,
            away_stats.corners,
            away_stats.yellow_cards,
            away_stats.red_cards,
        ) == (8, 3, 12, 4, 3, 0)

    runs = _import_runs(database)
    assert len(runs) == 1
    assert runs[0]["status"] == "completed"
    report = runs[0]["report"]
    assert report["created"] == 0
    assert report["updated"] == 1
    assert report["rows_accepted"] == 1
    assert report["rows_rejected"] == 0

    expected_fields = {
        "kickoff_utc",
        "status",
        "home_score",
        "away_score",
        "referee",
        "domicile.shots",
    }
    discrepancies = report["discrepancies"]
    by_field = {item["field"]: item for item in discrepancies}
    assert set(by_field) == expected_fields
    assert len(discrepancies) == len(expected_fields)
    for item in discrepancies:
        assert item["line"] == 2
    assert by_field["kickoff_utc"]["existing"] == "2025-08-16T12:00:00Z"
    assert by_field["kickoff_utc"]["incoming"] == "2025-08-16T14:00:00Z"
    assert by_field["status"]["existing"] == "scheduled"
    assert by_field["status"]["incoming"] == "FINISHED"
    assert by_field["home_score"]["existing"] == "1"
    assert by_field["home_score"]["incoming"] == "2"
    assert by_field["away_score"]["existing"] == "3"
    assert by_field["away_score"]["incoming"] == "1"
    assert by_field["referee"]["existing"] == "Manual Referee"
    assert by_field["referee"]["incoming"] == "Test Referee"
    assert by_field["domicile.shots"]["existing"] == "99"
    assert by_field["domicile.shots"]["incoming"] == "12"

    warnings = report["warnings"]
    assert len(warnings) == len(expected_fields)
    assert all(item["line"] == 2 for item in warnings)
    warning_text = "\n".join(item["reason"] for item in warnings)
    for field in expected_fields:
        assert field in warning_text
    assert "Avertissements" in out
    assert "écart" in out


def test_record_import_run_signale_echec_sur_stderr_sans_fuite(tmp_path):
    database_path = tmp_path / "sans_import_runs.db"
    engine = sa.create_engine(_sqlite_url(database_path))
    err = io.StringIO()
    database_url = "postgresql://user:SuperSecret123@localhost:5432/pitchside"
    try:
        football_data_uk._record_import_run(
            engine,
            file_name="rapport.csv",
            sha256="a" * 64,
            status="failed",
            started_at=datetime.now(timezone.utc),
            rows_total=0,
            rows_accepted=0,
            rows_rejected=0,
            report={"file": "rapport.csv", "status": "failed"},
            database_url=database_url,
            err=err,
        )
    finally:
        engine.dispose()

    text = err.getvalue()
    assert "Avertissement" in text
    assert "impossible d'enregistrer le rapport d'import" in text
    assert "import_runs" in text
    assert "rapport.csv" in text
    assert "SuperSecret123" not in text
    assert database_url not in text
    assert "postgresql://" not in text


def test_record_import_run_sanitize_url_et_mot_de_passe(monkeypatch):
    database_url = "postgresql://user:SuperSecret123@localhost:5432/pitchside"
    err = io.StringIO()

    class FakeSession:
        rolled_back = False
        closed = False

        def __init__(self, *args, **kwargs):
            pass

        def add(self, obj):
            pass

        def commit(self):
            raise RuntimeError(
                f"échec insertion avec {database_url} et mot de passe SuperSecret123"
            )

        def rollback(self):
            FakeSession.rolled_back = True

        def close(self):
            FakeSession.closed = True

    monkeypatch.setattr(football_data_uk, "Session", FakeSession)
    football_data_uk._record_import_run(
        object(),
        file_name="rapport.csv",
        sha256="b" * 64,
        status="failed",
        started_at=datetime.now(timezone.utc),
        rows_total=0,
        rows_accepted=0,
        rows_rejected=0,
        report={"file": "rapport.csv", "status": "failed"},
        database_url=database_url,
        err=err,
    )

    text = err.getvalue()
    assert "Avertissement" in text
    assert "RuntimeError" in text
    assert "***" in text
    assert "SuperSecret123" not in text
    assert database_url not in text
    assert "postgresql://" not in text
    assert "user:SuperSecret123" not in text
    assert FakeSession.rolled_back is True
    assert FakeSession.closed is True


def test_correction_champ_non_supporte_refusee_sans_ecriture(database):
    csv_path = _write_csv(database.parent / "correction_invalide.csv", [_row()])
    bad_corrections = database.parent / "corrections_invalides.csv"
    bad_corrections.write_text(
        "provider_id,field,value,reason\n"
        "E0:2025-2026:Arsenal:Chelsea,status,FINISHED,champ non supporté\n",
        encoding="utf-8",
    )
    snapshot_before = _data_snapshot(database)
    out = io.StringIO()
    err = io.StringIO()

    with pytest.raises(football_data_uk.ImporterError) as excinfo:
        football_data_uk.run_import(
            season=2025,
            files=[csv_path],
            apply=False,
            database_url=_sqlite_url(database),
            corrections_path=bad_corrections,
            out=out,
            err=err,
        )

    message = str(excinfo.value)
    assert "Champ de correction non supporté" in message
    assert "status" in message
    assert _data_snapshot(database) == snapshot_before
    assert _import_runs(database) == []


# ---------------------------------------------------------------------------
# 18. DB-03 : validation de l'hôte distant désigné (--allow-host), sans réseau
# ---------------------------------------------------------------------------


def _empecher_connexion_reelle(monkeypatch) -> list:
    """Remplace create_engine par une bombe qui lève si on tente de se connecter."""
    calls: list = []

    def bombe(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("aucune connexion réelle vers la base distante")

    monkeypatch.setattr(football_data_uk, "create_engine", bombe)
    return calls


def test_hote_different_de_allow_host_refuse(monkeypatch):
    with pytest.raises(football_data_uk.ImporterError) as excinfo:
        football_data_uk.validate_database_url(
            "postgresql://user:secret@db.evil.com:5432/pitchside",
            allow_host="db.example.com",
        )
    message = str(excinfo.value)
    assert "hôte non autorisé" in message
    assert "db.example.com" in message
    assert "secret" not in message
    assert "postgresql://" not in message
    assert "db.evil.com" not in message


def test_prefixe_refuse_quand_allow_host_est_domaine_parent(monkeypatch):
    with pytest.raises(football_data_uk.ImporterError) as excinfo:
        football_data_uk.validate_database_url(
            "postgresql://user:secret@db.example.com.evil.com:5432/pitchside",
            allow_host="db.example.com",
        )
    message = str(excinfo.value)
    assert "hôte non autorisé" in message
    assert "secret" not in message
    assert "postgresql://" not in message


def test_suffixe_refuse_sous_domaine_du_domaine_autorise(monkeypatch):
    with pytest.raises(football_data_uk.ImporterError) as excinfo:
        football_data_uk.validate_database_url(
            "postgresql://user:secret@trusted.evil.com:5432/pitchside",
            allow_host="evil.com",
        )
    message = str(excinfo.value)
    assert "hôte non autorisé" in message
    assert "secret" not in message
    assert "postgresql://" not in message


def test_sous_chaine_refuse_comparaison_exacte(monkeypatch):
    # "example" ne doit pas accepter "db.example.com" : comparaison exacte.
    with pytest.raises(football_data_uk.ImporterError) as excinfo:
        football_data_uk.validate_database_url(
            "postgresql://user:secret@db.example.com:5432/pitchside",
            allow_host="example",
        )
    assert "hôte non autorisé" in str(excinfo.value)


def test_validate_database_url_accepte_hote_exact_insensible_casse(monkeypatch):
    accepte = football_data_uk.validate_database_url(
        "postgresql://user:secret@DB.EXAMPLE.COM:5432/pitchside?sslmode=require",
        allow_host="db.example.com",
    )
    assert accepte == (
        "postgresql+psycopg://user:secret@DB.EXAMPLE.COM:5432/pitchside?sslmode=require"
    )


def test_hote_exact_accepte_sans_connexion_reelle(database, capsys, monkeypatch):
    csv_path = _write_csv(database.parent / "simple.csv", [_row()])
    before = _counts(database)
    calls = _empecher_connexion_reelle(monkeypatch)
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://user:secret@DB.EXAMPLE.COM:5432/pitchside?sslmode=require",
    )

    code = import_matches.main(
        [
            "--season",
            "2025",
            "--file",
            str(csv_path),
            "--apply",
            "--allow-host",
            "db.example.com",
        ]
    )
    captured = capsys.readouterr()
    text = captured.out + captured.err

    # La validation a accepté l'hôte exact (casse ignorée) : le moteur a
    # bien été instancié, mais la bombe empêche toute connexion réelle.
    assert code == 1
    assert len(calls) == 1
    assert "Impossible de créer le moteur de base de données" in text
    assert "secret" not in text
    assert "postgresql://" not in text
    assert _counts(database) == before
    assert _import_runs(database) == []


def test_sslmode_absent_refuse_quand_allow_host_est_defini(monkeypatch):
    with pytest.raises(football_data_uk.ImporterError) as excinfo:
        football_data_uk.validate_database_url(
            "postgresql://user:secret@db.example.com:5432/pitchside",
            allow_host="db.example.com",
        )
    message = str(excinfo.value)
    assert "sslmode" in message
    assert "secret" not in message
    assert "postgresql://" not in message


def test_host_pooler_refuse_meme_autorise(monkeypatch):
    with pytest.raises(football_data_uk.ImporterError) as excinfo:
        football_data_uk.validate_database_url(
            "postgresql://user:secret@db-pooler.example.com:5432/pitchside",
            allow_host="db-pooler.example.com",
        )
    message = str(excinfo.value)
    assert "-pooler" in message
    assert "secret" not in message
    assert "postgresql://" not in message


@pytest.mark.parametrize("param", ["host", "hostaddr", "service"])
def test_parametre_detenage_refuse_meme_en_localhost(monkeypatch, param):
    with pytest.raises(football_data_uk.ImporterError) as excinfo:
        football_data_uk.validate_database_url(
            f"postgresql://user@localhost:5432/db?{param}=evil.com",
        )
    message = str(excinfo.value)
    assert param in message
    assert "non autorisés" in message
    assert "secret" not in message


def test_parametre_host_refuse_pour_sqlite_aussi(monkeypatch):
    with pytest.raises(football_data_uk.ImporterError) as excinfo:
        football_data_uk.validate_database_url("sqlite:///base.db?host=evil.com")
    message = str(excinfo.value)
    assert "host" in message
    assert "non autorisés" in message


def test_aucune_fuite_url_ni_mot_de_passe_hote_refuse_via_cli(database, capsys, monkeypatch):
    csv_path = _write_csv(database.parent / "simple.csv", [_row()])
    remote_url = "postgresql://user:SuperSecret@db.example.com:5432/pitchside"
    monkeypatch.setenv("DATABASE_URL", remote_url)

    code = import_matches.main(["--season", "2025", "--file", str(csv_path), "--apply"])
    captured = capsys.readouterr()
    text = captured.out + captured.err

    assert code == 1
    assert "SuperSecret" not in text
    assert remote_url not in text
    assert "postgresql://" not in text
    assert "postgres://" not in text
    assert "db.example.com" in text
    assert "pitchside" in text
    assert "refusée" in text
