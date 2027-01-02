"""Tests DB-06 : importateur openfootball (JSON locaux fictifs, aucun réseau).

Les JSON et la plupart des référentiels CSV de clubs sont fictifs et écrits
dans ``tmp_path``. Chaque test utilise une base SQLite temporaire créée par
``db.init_db()``. Le référentiel réel ``importers/openfootball_clubs.csv``
(présent dans le dépôt, en lecture seule) est vérifié tel quel et utilisé via
le chemin par défaut dans un test dédié ; il n'est jamais modifié.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import sys
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterator

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["APP_ENV"] = "test"
os.environ.setdefault(
    "JWT_SECRET", "pitchside-test-secret-0123456789abcdefghijklmnopqrstuvwxyz"
)
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.pop("MIGRATION_DATABASE_URL", None)

import sqlalchemy as sa  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

import db  # noqa: E402
import import_openfootball  # noqa: E402
from importers import core, openfootball  # noqa: E402

FR_CLUBS = {
    "Paris SG": ("Paris Saint-Germain", "France"),
    "Marseille": ("Olympique de Marseille", "France"),
}


# ---------------------------------------------------------------------------
# Fixtures et helpers
# ---------------------------------------------------------------------------


@pytest.fixture()
def database(tmp_path, monkeypatch):
    database_path = tmp_path / "pitchside_openfootball.db"
    url = f"sqlite:///{database_path.as_posix()}"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.delenv("MIGRATION_DATABASE_URL", raising=False)
    db.dispose_engine()
    try:
        db.init_db()
        db.dispose_engine()
        yield {"url": url, "path": database_path, "tmp": tmp_path}
    finally:
        db.dispose_engine()


@contextmanager
def _session(url: str) -> Iterator[Session]:
    engine = sa.create_engine(url)
    try:
        with Session(engine, expire_on_commit=False) as session:
            yield session
    finally:
        engine.dispose()


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _clubs_file(path: Path, mapping: dict[str, tuple[str, str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["openfootball_name", "club_name", "country"])
        for open_name, (club_name, country) in mapping.items():
            writer.writerow([open_name, club_name, country])
    return path


def _write_json(path: Path, data) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _openfootball_rounds(matches, round_name="Matchday 1"):
    return {"rounds": [{"name": round_name, "matches": list(matches)}]}


def _match(
    team1: str,
    team2: str,
    *,
    date_value: str = "2025-08-16",
    time_value: str | None = "15:00",
    score=...,
    status: str | None = None,
) -> dict:
    raw: dict = {"team1": team1, "team2": team2, "date": date_value}
    if time_value is not None:
        raw["time"] = time_value
    if score is not ...:
        raw["score"] = score
    if status is not None:
        raw["status"] = status
    return raw


def _run(
    environment: dict,
    files,
    clubs_path: Path | None,
    *,
    apply: bool = False,
    season: int = 2025,
    source_commit: str = "abc123def456",
):
    out, err = io.StringIO(), io.StringIO()
    code = openfootball.run_import(
        season=season,
        files=list(files),
        source_commit=source_commit,
        apply=apply,
        database_url=environment["url"],
        clubs_path=clubs_path,
        out=out,
        err=err,
    )
    return code, out.getvalue(), err.getvalue()


def _counts(url: str) -> dict[str, int]:
    engine = sa.create_engine(url)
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


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _last_run(url: str) -> db.ImportRun:
    with _session(url) as session:
        run = session.scalars(
            select(db.ImportRun).order_by(db.ImportRun.id.desc())
        ).first()
        assert run is not None
        session.expunge(run)
        return run


# ---------------------------------------------------------------------------
# load_clubs : référentiel réel de 96 lignes uniques, doublon refusé
# ---------------------------------------------------------------------------


def test_load_clubs_referentiel_reel_96_lignes_uniques():
    real_path = ROOT / "importers" / "openfootball_clubs.csv"
    assert openfootball.DEFAULT_CLUBS_PATH == real_path
    assert real_path.exists()

    with real_path.open("r", encoding="utf-8-sig", newline="") as handle:
        raw_rows = list(csv.reader(handle))
    assert raw_rows[0] == ["league", "source_name", "club_name", "country"]
    data_rows = raw_rows[1:]
    assert len(data_rows) == 96
    assert all(row and any(cell.strip() for cell in row) for row in data_rows)
    assert all(len(row) == 4 for row in data_rows)
    # Les 5 ligues openfootball sont représentées.
    assert {row[0] for row in data_rows} == {
        "en.1",
        "es.1",
        "de.1",
        "it.1",
        "fr.1",
    }

    loaded = openfootball.load_clubs()
    assert len(loaded) == 96
    assert len(set(loaded)) == 96
    expected = {row[1]: (row[2], row[3]) for row in data_rows}
    assert loaded == expected
    for club_name, country in loaded.values():
        assert club_name.strip() != ""
        assert country.strip() != ""
    assert loaded["Paris Saint-Germain FC"] == (
        "Paris Saint-Germain FC",
        "France",
    )
    assert loaded["Olympique de Marseille"] == (
        "Olympique de Marseille",
        "France",
    )


def test_load_clubs_csv_fictif_96_lignes_uniques(tmp_path):
    rows = {
        f"Open Club {index:03d}": (f"Club {index:03d}", f"Country {index % 5}")
        for index in range(96)
    }
    path = _clubs_file(tmp_path / "clubs96.csv", rows)
    loaded = openfootball.load_clubs(path)
    assert len(loaded) == 96
    assert loaded["Open Club 000"] == ("Club 000", "Country 0")
    assert loaded["Open Club 095"] == ("Club 095", "Country 0")
    assert sorted(loaded) == sorted(rows)


def test_load_clubs_doublon_leve_importer_error(tmp_path):
    path = tmp_path / "clubs_doublon.csv"
    path.write_text(
        "openfootball_name,club_name,country\n"
        "Paris SG,Paris Saint-Germain,France\n"
        "Paris SG,Paris SG bis,France\n",
        encoding="utf-8",
    )
    with pytest.raises(openfootball.ImporterError):
        openfootball.load_clubs(path)


# ---------------------------------------------------------------------------
# 1. Simulation sans --apply : aucune écriture
# ---------------------------------------------------------------------------


def test_simulation_sans_apply_aucune_ecriture(database, tmp_path):
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    score={"ft": [2, 1], "ht": [1, 0]},
                )
            ],
            "Matchday 3",
        ),
    )
    before = _counts(database["url"])
    code, out, err = _run(database, [json_path], clubs, apply=False)

    assert code == 0
    assert err == ""
    assert "simulation" in out.lower()
    assert "Statut : completed" in out
    after = _counts(database["url"])
    assert after == before
    assert all(value == 0 for value in after.values())
    assert after["import_runs"] == 0


# ---------------------------------------------------------------------------
# 2. Import --apply : schéma complet
# ---------------------------------------------------------------------------


def test_import_apply_cree_competition_saison_clubs_matchs_et_import_run(
    database, tmp_path
):
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    date_value="2025-08-16",
                    time_value="15:00",
                    score={"ft": [2, 1], "ht": [1, 0]},
                )
            ],
            "Matchday 3",
        ),
    )
    digest = _digest(json_path)
    code, out, err = _run(
        database, [json_path], clubs, apply=True, source_commit="deadbeefcafe"
    )

    assert code == 0
    assert err == ""
    assert "Statut : completed" in out

    with _session(database["url"]) as session:
        competitions = session.scalars(select(db.Competition)).all()
        assert len(competitions) == 1
        competition = competitions[0]
        assert competition.code == "FL1"
        assert competition.name == "Ligue 1"
        assert competition.country == "France"
        assert competition.source == "openfootball"

        seasons = session.scalars(select(db.Season)).all()
        assert len(seasons) == 1
        season = seasons[0]
        assert season.competition_id == competition.id
        assert season.start_year == 2025
        assert season.label == "2025/2026"
        assert season.source == "openfootball"

        db_clubs = session.scalars(select(db.Club).order_by(db.Club.id)).all()
        assert len(db_clubs) == 2
        by_name = {club.name: club for club in db_clubs}
        assert set(by_name) == {
            "Paris Saint-Germain",
            "Olympique de Marseille",
        }
        for club_name, country in (
            ("Paris Saint-Germain", "France"),
            ("Olympique de Marseille", "France"),
        ):
            club = by_name[club_name]
            assert club.name == club_name
            assert club.country == country
            assert club.source == "openfootball"
            assert club.data_complete is False
            assert club.locked_fields == []

        club_ext = session.scalars(select(db.ClubExternalId)).all()
        assert len(club_ext) == 2
        pairs = {(item.provider, item.provider_id) for item in club_ext}
        assert pairs == {
            ("openfootball", "Paris SG"),
            ("openfootball", "Marseille"),
        }

        links = session.scalars(select(db.ClubCompetition)).all()
        assert len(links) == 2
        assert {link.competition_code for link in links} == {"FL1"}
        assert {link.club_id for link in links} == {club.id for club in db_clubs}

        matches = session.scalars(select(db.Match)).all()
        assert len(matches) == 1
        match = matches[0]
        assert match.source == "openfootball"
        assert match.status == "FINISHED"
        assert match.home_score == 2
        assert match.away_score == 1
        assert match.home_ht_score == 1
        assert match.away_ht_score == 0
        assert match.matchday == 3
        assert match.match_date == date(2025, 8, 16)
        assert _as_utc(match.kickoff_utc) == datetime(
            2025, 8, 16, 13, 0, tzinfo=timezone.utc
        )
        assert match.locked_fields == []

        match_ext = session.scalars(select(db.MatchExternalId)).all()
        assert len(match_ext) == 1
        assert match_ext[0].match_id == match.id
        assert match_ext[0].provider == "openfootball"
        assert match_ext[0].provider_id == (
            "fr.1:2025-2026:Paris SG:Marseille"
        )

    run = _last_run(database["url"])
    assert run.provider == "openfootball"
    assert run.file_name == "fr.1.json"
    assert run.file_sha256 == digest
    assert run.status == "completed"
    assert run.rows_total == 1
    assert run.rows_accepted == 1
    assert run.rows_rejected == 0
    assert run.report["source_commit"] == "deadbeefcafe"
    assert run.report["commit"] == "deadbeefcafe"
    assert run.report["sha256"] == digest
    assert run.report["file"] == "fr.1.json"
    assert run.report["provider"] == "openfootball"
    assert run.report["source"] == "openfootball"
    assert run.report["status"] == "completed"
    assert run.report["created"] == 1
    assert run.report["updated"] == 0
    assert run.report["unchanged"] == 0
    assert run.report["attached"] == 0


def test_import_avec_referentiel_reel_par_defaut_sans_clubs_path(database, tmp_path):
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris Saint-Germain FC",
                    "Olympique de Marseille",
                    date_value="2025-08-16",
                    time_value="15:00",
                    score={"ft": [2, 1], "ht": [1, 0]},
                )
            ],
            "Matchday 1",
        ),
    )
    # clubs_path=None : le chemin par défaut (référentiel réel) est utilisé.
    code, out, err = _run(
        database, [json_path], None, apply=True, source_commit="realref123"
    )
    assert code == 0
    assert err == ""
    assert "Statut : completed" in out

    with _session(database["url"]) as session:
        competitions = session.scalars(select(db.Competition)).all()
        assert [competition.code for competition in competitions] == ["FL1"]

        db_clubs = session.scalars(select(db.Club).order_by(db.Club.name)).all()
        assert {
            club.name: (club.country, club.source, club.data_complete, club.locked_fields)
            for club in db_clubs
        } == {
            "Olympique de Marseille": ("France", "openfootball", False, []),
            "Paris Saint-Germain FC": ("France", "openfootball", False, []),
        }

        club_ext = session.scalars(select(db.ClubExternalId)).all()
        assert {(item.provider, item.provider_id) for item in club_ext} == {
            ("openfootball", "Olympique de Marseille"),
            ("openfootball", "Paris Saint-Germain FC"),
        }

        match = session.scalars(select(db.Match)).one()
        assert match.status == "FINISHED"
        assert match.home_score == 2
        assert match.away_score == 1
        assert match.home_ht_score == 1
        assert match.away_ht_score == 0
        assert match.source == "openfootball"
        assert _as_utc(match.kickoff_utc) == datetime(
            2025, 8, 16, 13, 0, tzinfo=timezone.utc
        )

        match_ext = session.scalars(select(db.MatchExternalId)).one()
        assert match_ext.provider == "openfootball"
        assert match_ext.provider_id == (
            "fr.1:2025-2026:Paris Saint-Germain FC:Olympique de Marseille"
        )

    run = _last_run(database["url"])
    assert run.status == "completed"
    assert run.file_name == "fr.1.json"
    assert run.report["created"] == 1
    assert run.report["source_commit"] == "realref123"


# ---------------------------------------------------------------------------
# 3. Réimport à l'identique : unchanged, aucun doublon
# ---------------------------------------------------------------------------


def test_reimport_identique_unchanged_sans_doublon(database, tmp_path):
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    score={"ft": [2, 1], "ht": [1, 0]},
                )
            ],
            "Matchday 3",
        ),
    )
    first_code, _, _ = _run(database, [json_path], clubs, apply=True)
    assert first_code == 0
    before = _counts(database["url"])

    second_code, out, err = _run(database, [json_path], clubs, apply=True)
    assert second_code == 0
    assert err == ""
    assert "Statut : completed" in out

    after = _counts(database["url"])
    for table in before:
        if table == "import_runs":
            assert after[table] == before[table] + 1
        else:
            assert after[table] == before[table], table

    run = _last_run(database["url"])
    assert run.status == "completed"
    assert run.report["unchanged"] == 1
    assert run.report["created"] == 0
    assert run.report["updated"] == 0

    with _session(database["url"]) as session:
        assert len(session.scalars(select(db.Match)).all()) == 1
        external_ids = session.scalars(select(db.MatchExternalId)).all()
        assert len(external_ids) == 1
        assert external_ids[0].provider_id == (
            "fr.1:2025-2026:Paris SG:Marseille"
        )


# ---------------------------------------------------------------------------
# 4. Champs verrouillés conservés
# ---------------------------------------------------------------------------


def test_champs_verrouilles_conserves(database, tmp_path):
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    score={"ft": [2, 1], "ht": [1, 0]},
                )
            ],
            "Matchday 3",
        ),
    )
    assert _run(database, [json_path], clubs, apply=True)[0] == 0

    with _session(database["url"]) as session:
        match = session.scalars(select(db.Match)).one()
        match.locked_fields = ["home_score"]
        session.commit()

    _write_json(
        json_path,
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    score={"ft": [3, 2], "ht": [0, 2]},
                )
            ],
            "Matchday 3",
        ),
    )
    code, _, err = _run(database, [json_path], clubs, apply=True)
    assert code == 0
    assert err == ""

    with _session(database["url"]) as session:
        match = session.scalars(select(db.Match)).one()
        assert match.home_score == 2  # verrouillé : inchangé
        assert match.away_score == 2  # non verrouillé : mis à jour
        assert match.home_ht_score == 0
        assert match.away_ht_score == 2
        assert match.locked_fields == ["home_score"]

    run = _last_run(database["url"])
    assert run.report["updated"] == 1
    assert run.report["created"] == 0


# ---------------------------------------------------------------------------
# 5. Valeur absente n'efface rien
# ---------------------------------------------------------------------------


def test_valeurs_absentes_n_effacent_pas_les_valeurs_existantes(database, tmp_path):
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    date_value="2025-08-16",
                    time_value="00:30",
                    score={"ft": [2, 1], "ht": [1, 0]},
                )
            ],
            "Matchday 3",
        ),
    )
    assert _run(database, [json_path], clubs, apply=True)[0] == 0

    with _session(database["url"]) as session:
        match = session.scalars(select(db.Match)).one()
        # 00:30 heure de Paris en été = 22:30 UTC la veille.
        assert _as_utc(match.kickoff_utc) == datetime(
            2025, 8, 15, 22, 30, tzinfo=timezone.utc
        )
        assert match.match_date == date(2025, 8, 15)
        assert match.matchday == 3
        assert match.home_ht_score == 1
        assert match.away_ht_score == 0

    # Réimport : time retiré, ht retiré, Matchday retiré (nom sans numéro).
    _write_json(
        json_path,
        {
            "matches": [
                {
                    "team1": "Paris SG",
                    "team2": "Marseille",
                    "date": "2025-08-16",
                    "score": {"ft": [2, 1]},
                }
            ]
        },
    )
    code, _, err = _run(database, [json_path], clubs, apply=True)
    assert code == 0
    assert err == ""

    with _session(database["url"]) as session:
        match = session.scalars(select(db.Match)).one()
        assert _as_utc(match.kickoff_utc) == datetime(
            2025, 8, 15, 22, 30, tzinfo=timezone.utc
        )
        assert match.match_date == date(2025, 8, 15)
        assert match.matchday == 3
        assert match.home_ht_score == 1
        assert match.away_ht_score == 0
        assert match.home_score == 2
        assert match.away_score == 1

    run = _last_run(database["url"])
    assert run.status == "completed"
    assert run.report["unchanged"] == 1

    # Score absent (statut non annulé) : ligne rejetée, fichier annulé,
    # aucune valeur existante n'est effacée.
    _write_json(
        json_path,
        {
            "matches": [
                {
                    "team1": "Paris SG",
                    "team2": "Marseille",
                    "date": "2025-08-16",
                }
            ]
        },
    )
    code, _, _ = _run(database, [json_path], clubs, apply=True)
    assert code == 1
    run = _last_run(database["url"])
    assert run.status == "failed"
    assert any(
        "statut sans score" in item["reason"] for item in run.report["rejected"]
    )

    with _session(database["url"]) as session:
        match = session.scalars(select(db.Match)).one()
        assert _as_utc(match.kickoff_utc) == datetime(
            2025, 8, 15, 22, 30, tzinfo=timezone.utc
        )
        assert match.match_date == date(2025, 8, 15)
        assert match.matchday == 3
        assert match.home_ht_score == 1
        assert match.away_ht_score == 0
        assert match.home_score == 2
        assert match.away_score == 1


# ---------------------------------------------------------------------------
# 6. Heures d'été / d'hiver pour les 5 fuseaux + championnats déduits
# ---------------------------------------------------------------------------


def test_heures_ete_hiver_5_fuseaux_et_championnats(database, tmp_path):
    leagues = [
        # clé, code, été UTC, hiver UTC, pays
        ("en.1", "PL", 14, 15, "England"),
        ("es.1", "PD", 13, 14, "Spain"),
        ("de.1", "BL1", 13, 14, "Germany"),
        ("it.1", "SA", 13, 14, "Italy"),
        ("fr.1", "FL1", 13, 14, "France"),
    ]
    clubs: dict[str, tuple[str, str]] = {}
    files = []
    expected: dict[str, tuple[str, datetime, date]] = {}

    for key, code, summer_hour, winter_hour, country in leagues:
        summer_home = f"{code} Summer Home"
        summer_away = f"{code} Summer Away"
        winter_home = f"{code} Winter Home"
        winter_away = f"{code} Winter Away"
        for raw_name in (summer_home, summer_away, winter_home, winter_away):
            clubs[raw_name] = (f"{raw_name} FC", country)
        matches = [
            _match(
                summer_home,
                summer_away,
                date_value="2025-08-16",
                time_value="15:00",
                score={"ft": [1, 0]},
            ),
            _match(
                winter_home,
                winter_away,
                date_value="2026-01-10",
                time_value="15:00",
                score={"ft": [0, 0]},
            ),
        ]
        path = _write_json(
            tmp_path / f"{key}.json",
            _openfootball_rounds(matches, "Matchday 1"),
        )
        files.append(path)
        expected[f"{key}:2025-2026:{summer_home}:{summer_away}"] = (
            code,
            datetime(2025, 8, 16, summer_hour, 0, tzinfo=timezone.utc),
            date(2025, 8, 16),
        )
        expected[f"{key}:2025-2026:{winter_home}:{winter_away}"] = (
            code,
            datetime(2026, 1, 10, winter_hour, 0, tzinfo=timezone.utc),
            date(2026, 1, 10),
        )

    clubs_path = _clubs_file(tmp_path / "clubs.csv", clubs)
    code, out, err = _run(database, files, clubs_path, apply=True)
    assert code == 0
    assert err == ""
    assert out.count("Statut : completed") == 5

    with _session(database["url"]) as session:
        rows = session.execute(
            select(
                db.MatchExternalId.provider_id,
                db.Match,
                db.Competition.code,
                db.Season.label,
            )
            .join(db.Match, db.MatchExternalId.match_id == db.Match.id)
            .join(db.Season, db.Match.season_id == db.Season.id)
            .join(db.Competition, db.Season.competition_id == db.Competition.id)
        ).all()
        assert len(rows) == 10
        seen_provider_ids = set()
        seen_codes = set()
        for provider_id, match, competition_code, season_label in rows:
            seen_provider_ids.add(provider_id)
            seen_codes.add(competition_code)
            expected_code, expected_kickoff, expected_date = expected[provider_id]
            assert competition_code == expected_code
            assert season_label == "2025/2026"
            assert _as_utc(match.kickoff_utc) == expected_kickoff
            assert match.match_date == expected_date
        assert seen_provider_ids == set(expected)
        assert seen_codes == {"PL", "PD", "BL1", "SA", "FL1"}


# ---------------------------------------------------------------------------
# 7. Sans heure : kickoff_utc None, match_date = date locale fournie
# ---------------------------------------------------------------------------


def test_sans_heure_kickoff_none_et_match_date_locale(database, tmp_path):
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    date_value="2025-08-16",
                    time_value=None,
                    score={"ft": [1, 0]},
                )
            ],
            "Matchday 2",
        ),
    )
    code, _, err = _run(database, [json_path], clubs, apply=True)
    assert code == 0
    assert err == ""
    with _session(database["url"]) as session:
        match = session.scalars(select(db.Match)).one()
        assert match.kickoff_utc is None
        assert match.match_date == date(2025, 8, 16)
        assert match.matchday == 2


# ---------------------------------------------------------------------------
# 8. Score liste [0, 0] accepté / toute autre liste rejetée
# ---------------------------------------------------------------------------


def test_score_liste_zero_zero_accepte(database, tmp_path):
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    score=[0, 0],
                )
            ],
            "Matchday 1",
        ),
    )
    code, _, err = _run(database, [json_path], clubs, apply=True)
    assert code == 0
    assert err == ""
    with _session(database["url"]) as session:
        match = session.scalars(select(db.Match)).one()
        assert match.home_score == 0
        assert match.away_score == 0
        assert match.home_ht_score is None
        assert match.away_ht_score is None
        assert match.status == "FINISHED"
    run = _last_run(database["url"])
    assert run.status == "completed"
    assert run.report["created"] == 1


def test_score_liste_autre_que_zero_zero_rejette_fichier_annule(database, tmp_path):
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    score=[1, 0],
                )
            ],
            "Matchday 1",
        ),
    )
    code, out, err = _run(database, [json_path], clubs, apply=True)
    assert code == 1
    assert "Statut : failed" in out
    assert err == ""

    counts = _counts(database["url"])
    assert counts["matches"] == 0
    assert counts["match_external_ids"] == 0
    assert counts["competitions"] == 0
    assert counts["seasons"] == 0
    assert counts["clubs"] == 0
    assert counts["club_external_ids"] == 0
    assert counts["import_runs"] == 1

    run = _last_run(database["url"])
    assert run.status == "failed"
    assert run.report["rows_rejected"] == 1
    assert any(
        "score invalide" in item["reason"] for item in run.report["rejected"]
    )


# ---------------------------------------------------------------------------
# 9. Match annulé : statut CANCELLED et scores None
# ---------------------------------------------------------------------------


def test_match_annule_statut_cancelled_scores_none(database, tmp_path):
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    score={"ft": [2, 1], "ht": [1, 0]},
                    status="canceled",
                )
            ],
            "Matchday 4",
        ),
    )
    code, _, err = _run(database, [json_path], clubs, apply=True)
    assert code == 0
    assert err == ""
    with _session(database["url"]) as session:
        match = session.scalars(select(db.Match)).one()
        assert match.status == "CANCELLED"
        assert match.home_score is None
        assert match.away_score is None
        assert match.home_ht_score is None
        assert match.away_ht_score is None
        assert match.matchday == 4


# ---------------------------------------------------------------------------
# 10. Club inconnu : ligne rejetée, fichier entier annulé
# ---------------------------------------------------------------------------


def test_club_inconnu_rejette_et_annule_tout_le_fichier(database, tmp_path):
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Club Inconnu",
                    score={"ft": [1, 0]},
                )
            ],
            "Matchday 1",
        ),
    )
    code, out, _ = _run(database, [json_path], clubs, apply=True)
    assert code == 1
    assert "Statut : failed" in out

    counts = _counts(database["url"])
    for table in (
        "competitions",
        "seasons",
        "clubs",
        "club_external_ids",
        "club_competitions",
        "matches",
        "match_external_ids",
    ):
        assert counts[table] == 0, table
    assert counts["import_runs"] == 1

    run = _last_run(database["url"])
    assert run.status == "failed"
    assert any(
        "club inconnu" in item["reason"] for item in run.report["rejected"]
    )


# ---------------------------------------------------------------------------
# 11. Rattachement à un match existant d'une autre source
# ---------------------------------------------------------------------------


def _seed_other_source_match(
    url: str,
    *,
    match_date: date,
    status: str = "FINISHED",
    season_start: int = 2025,
) -> int:
    with _session(url) as session:
        competition = db.Competition(
            code="FL1",
            name="Ligue 1",
            country="France",
            source="other-source",
            extra={},
            locked_fields=[],
        )
        session.add(competition)
        session.flush()
        season = db.Season(
            competition_id=competition.id,
            start_year=season_start,
            label=f"{season_start}/{season_start + 1}",
            source="other-source",
            extra={},
            locked_fields=[],
        )
        session.add(season)
        session.flush()
        home = db.Club(
            name="Paris Saint-Germain",
            country="France",
            source="other-source",
            data_complete=True,
            extra={},
            locked_fields=[],
        )
        away = db.Club(
            name="Olympique de Marseille",
            country="France",
            source="other-source",
            data_complete=True,
            extra={},
            locked_fields=[],
        )
        session.add_all([home, away])
        session.flush()
        match = db.Match(
            season_id=season.id,
            home_club_id=home.id,
            away_club_id=away.id,
            match_date=match_date,
            kickoff_utc=datetime(2025, 8, 16, 12, 0, tzinfo=timezone.utc),
            status=status,
            home_score=1,
            away_score=1,
            home_ht_score=0,
            away_ht_score=1,
            matchday=2,
            source="other-source",
            extra={"origin": "seed"},
            locked_fields=["venue"],
        )
        session.add(match)
        session.commit()
        return match.id


def test_rattachement_match_autre_source_meme_date(database, tmp_path):
    match_id = _seed_other_source_match(
        database["url"], match_date=date(2025, 8, 16)
    )
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    date_value="2025-08-16",
                    time_value="15:00",
                    score={"ft": [2, 1], "ht": [1, 0]},
                )
            ],
            "Matchday 4",
        ),
    )
    code, out, err = _run(database, [json_path], clubs, apply=True)
    assert code == 0
    assert err == ""
    assert "Statut : completed" in out

    with _session(database["url"]) as session:
        matches = session.scalars(select(db.Match)).all()
        assert len(matches) == 1
        match = matches[0]
        assert match.id == match_id
        # Aucun champ existant modifié ni complété.
        assert match.status == "FINISHED"
        assert match.home_score == 1
        assert match.away_score == 1
        assert match.home_ht_score == 0
        assert match.away_ht_score == 1
        assert match.matchday == 2
        assert match.source == "other-source"
        assert match.extra == {"origin": "seed"}
        assert match.locked_fields == ["venue"]
        assert match.match_date == date(2025, 8, 16)
        assert _as_utc(match.kickoff_utc) == datetime(
            2025, 8, 16, 12, 0, tzinfo=timezone.utc
        )

        external_ids = session.scalars(select(db.MatchExternalId)).all()
        assert len(external_ids) == 1
        assert external_ids[0].match_id == match_id
        assert external_ids[0].provider == "openfootball"
        assert external_ids[0].provider_id == (
            "fr.1:2025-2026:Paris SG:Marseille"
        )

    run = _last_run(database["url"])
    assert run.status == "completed"
    assert run.report["attached"] == 1
    assert run.report["created"] == 0
    assert run.report["updated"] == 0
    assert run.report["unchanged"] == 0
    assert run.report["rows_accepted"] == 1
    assert len(run.report["discrepancies"]) > 0
    assert len(run.report["warnings"]) > 0
    assert any(
        item["field"] == "home_score" for item in run.report["discrepancies"]
    )


def test_rattachement_date_differente_rejette_et_annule(database, tmp_path):
    match_id = _seed_other_source_match(
        database["url"], match_date=date(2025, 8, 17)
    )
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    date_value="2025-08-16",
                    time_value="15:00",
                    score={"ft": [2, 1], "ht": [1, 0]},
                )
            ],
            "Matchday 4",
        ),
    )
    code, out, _ = _run(database, [json_path], clubs, apply=True)
    assert code == 1
    assert "Statut : failed" in out

    run = _last_run(database["url"])
    assert run.status == "failed"
    assert any(
        "date différente du match existant" in item["reason"]
        for item in run.report["rejected"]
    )
    assert run.report["attached"] == 0

    with _session(database["url"]) as session:
        matches = session.scalars(select(db.Match)).all()
        assert len(matches) == 1
        match = matches[0]
        assert match.id == match_id
        assert match.match_date == date(2025, 8, 17)
        assert match.home_score == 1
        assert match.away_score == 1
        assert match.matchday == 2
        assert match.source == "other-source"
        assert match.extra == {"origin": "seed"}
        assert match.locked_fields == ["venue"]
        external_ids = session.scalars(
            select(db.MatchExternalId).where(
                db.MatchExternalId.provider == "openfootball"
            )
        ).all()
        assert external_ids == []


# ---------------------------------------------------------------------------
# 12. Hôte distant refusé sans connexion / --allow-host
# ---------------------------------------------------------------------------


REMOTE_URL = "postgresql://user:secret@db.example.com:5432/pitchside"


def test_validate_database_url_hote_distant_refuse_sans_fuite():
    with pytest.raises(core.ImporterError) as exc_info:
        core.validate_database_url(REMOTE_URL)
    message = str(exc_info.value)
    assert "secret" not in message
    assert REMOTE_URL not in message
    assert "postgresql://" not in message

    accepted = core.validate_database_url(
        REMOTE_URL + "?sslmode=require", allow_host="db.example.com"
    )
    assert accepted.startswith("postgresql+psycopg://")
    assert "sslmode=require" in accepted

    with pytest.raises(core.ImporterError) as exc_info:
        core.validate_database_url(
            "postgresql://user:secret@db-pooler.example.com:5432/pitchside"
            "?sslmode=require",
            allow_host="db-pooler.example.com",
        )
    assert "secret" not in str(exc_info.value)

    with pytest.raises(core.ImporterError) as exc_info:
        core.validate_database_url(
            REMOTE_URL, allow_host="db.example.com"
        )
    assert "sslmode" in str(exc_info.value)

    with pytest.raises(core.ImporterError) as exc_info:
        core.validate_database_url(
            REMOTE_URL + "?sslmode=require", allow_host="autre.example.com"
        )
    assert "secret" not in str(exc_info.value)


def _prepare_cli_files(tmp_path):
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    score={"ft": [1, 0]},
                )
            ],
            "Matchday 1",
        ),
    )
    return clubs, json_path


def test_cli_hote_distant_refuse_sans_connexion_ni_fuite(
    tmp_path, monkeypatch, capsys
):
    clubs, json_path = _prepare_cli_files(tmp_path)
    monkeypatch.setattr(openfootball, "DEFAULT_CLUBS_PATH", clubs)
    monkeypatch.setenv("DATABASE_URL", REMOTE_URL)

    calls = []

    def exploding_create_engine(*args, **kwargs):
        calls.append((args, kwargs))
        raise RuntimeError("connexion réseau interdite dans les tests")

    monkeypatch.setattr(core, "create_engine", exploding_create_engine)

    code = import_openfootball.main(
        [
            "--season",
            "2025",
            "--source-commit",
            "abc123",
            "--file",
            str(json_path),
        ]
    )
    captured = capsys.readouterr()
    assert code == 1
    assert calls == []
    output = captured.out + captured.err
    assert "secret" not in output
    assert REMOTE_URL not in output
    assert "postgresql://" not in output
    assert "Erreur" in captured.err


def test_cli_allow_host_valide_puis_echec_creation_moteur_sans_connexion(
    tmp_path, monkeypatch, capsys
):
    clubs, json_path = _prepare_cli_files(tmp_path)
    monkeypatch.setattr(openfootball, "DEFAULT_CLUBS_PATH", clubs)
    url = REMOTE_URL + "?sslmode=require"
    monkeypatch.setenv("DATABASE_URL", url)

    calls = []

    def exploding_create_engine(*args, **kwargs):
        calls.append((args, kwargs))
        raise RuntimeError("connexion réseau interdite dans les tests")

    monkeypatch.setattr(core, "create_engine", exploding_create_engine)

    code = import_openfootball.main(
        [
            "--season",
            "2025",
            "--source-commit",
            "abc123",
            "--file",
            str(json_path),
            "--allow-host",
            "db.example.com",
        ]
    )
    captured = capsys.readouterr()
    assert code == 1
    assert len(calls) == 1
    called_url = calls[0][0][0]
    assert called_url.startswith("postgresql+psycopg://")
    assert "sslmode=require" in called_url
    output = captured.out + captured.err
    assert "secret" not in output
    assert url not in output
    assert "postgresql://" not in output


def test_cli_allow_host_refuse_pooler_et_sslmode_absent(
    tmp_path, monkeypatch, capsys
):
    clubs, json_path = _prepare_cli_files(tmp_path)
    monkeypatch.setattr(openfootball, "DEFAULT_CLUBS_PATH", clubs)

    calls = []

    def exploding_create_engine(*args, **kwargs):
        calls.append((args, kwargs))
        raise RuntimeError("connexion réseau interdite dans les tests")

    monkeypatch.setattr(core, "create_engine", exploding_create_engine)

    # Pooler refusé même si l'hôte est passé à --allow-host.
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://user:secret@db-pooler.example.com:5432/pitchside"
        "?sslmode=require",
    )
    code = import_openfootball.main(
        [
            "--season",
            "2025",
            "--source-commit",
            "abc123",
            "--file",
            str(json_path),
            "--allow-host",
            "db-pooler.example.com",
        ]
    )
    captured = capsys.readouterr()
    assert code == 1
    assert calls == []
    assert "pooler" in captured.err
    assert "secret" not in captured.out + captured.err

    # sslmode absent ou insuffisant : refusé.
    monkeypatch.setenv("DATABASE_URL", REMOTE_URL)
    code = import_openfootball.main(
        [
            "--season",
            "2025",
            "--source-commit",
            "abc123",
            "--file",
            str(json_path),
            "--allow-host",
            "db.example.com",
        ]
    )
    captured = capsys.readouterr()
    assert code == 1
    assert calls == []
    assert "sslmode" in captured.err
    assert "secret" not in captured.out + captured.err


# ---------------------------------------------------------------------------
# 13. Un rejet annule le fichier ; un autre fichier valide est importé
# ---------------------------------------------------------------------------


def test_rejet_annule_un_fichier_sans_bloquer_l_autre(database, tmp_path):
    clubs_mapping = {
        "Paris SG": ("Paris Saint-Germain", "France"),
        "Marseille": ("Olympique de Marseille", "France"),
        "Madrid A": ("Madrid A CF", "Spain"),
        "Madrid B": ("Madrid B CF", "Spain"),
    }
    clubs = _clubs_file(tmp_path / "clubs.csv", clubs_mapping)
    bad_file = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    score={"ft": [1, 0]},
                ),
                _match(
                    "Paris SG",
                    "Club Inconnu",
                    score={"ft": [1, 0]},
                ),
            ],
            "Matchday 1",
        ),
    )
    good_file = _write_json(
        tmp_path / "es.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Madrid A",
                    "Madrid B",
                    date_value="2025-08-17",
                    time_value="21:00",
                    score={"ft": [2, 2], "ht": [1, 1]},
                )
            ],
            "Matchday 1",
        ),
    )

    code, out, err = _run(
        database, [bad_file, good_file], clubs, apply=True
    )
    assert code == 1
    assert err == ""
    assert out.count("Statut : failed") == 1
    assert out.count("Statut : completed") == 1

    with _session(database["url"]) as session:
        competitions = session.scalars(select(db.Competition)).all()
        assert [competition.code for competition in competitions] == ["PD"]
        seasons = session.scalars(select(db.Season)).all()
        assert len(seasons) == 1
        assert seasons[0].label == "2025/2026"
        db_clubs = session.scalars(select(db.Club)).all()
        assert {club.name for club in db_clubs} == {"Madrid A CF", "Madrid B CF"}
        matches = session.scalars(select(db.Match)).all()
        assert len(matches) == 1
        assert matches[0].home_score == 2
        assert matches[0].away_score == 2
        external_ids = session.scalars(select(db.MatchExternalId)).all()
        assert [item.provider_id for item in external_ids] == [
            "es.1:2025-2026:Madrid A:Madrid B"
        ]

        runs = session.scalars(
            select(db.ImportRun).order_by(db.ImportRun.id)
        ).all()
        assert [run.status for run in runs] == ["failed", "completed"]
        assert runs[0].file_name == "fr.1.json"
        assert any(
            "club inconnu" in item["reason"]
            for item in runs[0].report["rejected"]
        )
        assert runs[1].file_name == "es.1.json"
        assert runs[1].report["created"] == 1


# ---------------------------------------------------------------------------
# 14. Non-régression : échec de conversion isolé par fichier
# ---------------------------------------------------------------------------


def test_echec_conversion_isole_par_fichier_boucle_continue(database, tmp_path):
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    malformed = tmp_path / "de.1.json"
    malformed.write_text('{"rounds": [', encoding="utf-8")
    unknown_league = _write_json(
        tmp_path / "zz.9.json",
        _openfootball_rounds(
            [_match("Club A", "Club B", score={"ft": [1, 0]})],
            "Matchday 1",
        ),
    )
    good_file = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    score={"ft": [2, 1], "ht": [1, 0]},
                )
            ],
            "Matchday 1",
        ),
    )

    # Simulation : les deux fichiers en échec n'arrêtent pas le traitement du
    # fichier valide, et aucun ImportRun n'est écrit.
    code, out, err = _run(
        database, [malformed, unknown_league, good_file], clubs, apply=False
    )
    assert code == 1
    assert out.count("Statut : failed") == 2
    assert out.count("Statut : completed") == 1
    assert "Erreur" in err
    counts = _counts(database["url"])
    assert all(value == 0 for value in counts.values())
    assert counts["import_runs"] == 0

    # Application : deux ImportRun failed avec error, un completed ; le fichier
    # valide est bien importé et aucun arrêt de la boucle n'intervient.
    code, out, err = _run(
        database, [malformed, unknown_league, good_file], clubs, apply=True
    )
    assert code == 1
    assert out.count("Statut : failed") == 2
    assert out.count("Statut : completed") == 1
    assert "Erreur" in err

    with _session(database["url"]) as session:
        runs = session.scalars(
            select(db.ImportRun).order_by(db.ImportRun.id)
        ).all()
        assert [run.file_name for run in runs] == [
            "de.1.json",
            "zz.9.json",
            "fr.1.json",
        ]
        assert [run.status for run in runs] == ["failed", "failed", "completed"]
        for failed_run in runs[:2]:
            assert failed_run.report["status"] == "failed"
            assert failed_run.report.get("error")
            assert failed_run.rows_total == 0
            assert failed_run.rows_accepted == 0
            assert failed_run.rows_rejected == 0
        assert runs[2].report["status"] == "completed"
        assert runs[2].report["created"] == 1

        competitions = session.scalars(select(db.Competition)).all()
        assert [competition.code for competition in competitions] == ["FL1"]
        matches = session.scalars(select(db.Match)).all()
        assert len(matches) == 1
        assert matches[0].source == "openfootball"
        assert matches[0].home_score == 2
        assert matches[0].away_score == 1


def test_json_invalide_seul_sans_exception_non_geree(database, tmp_path):
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    malformed = tmp_path / "fr.1.json"
    malformed.write_text('{"matches": [', encoding="utf-8")

    # Simulation : pas d'exception non gérée, code 1, aucune écriture.
    code, out, err = _run(database, [malformed], clubs, apply=False)
    assert code == 1
    assert "Statut : failed" in out
    assert "Erreur" in err
    counts = _counts(database["url"])
    assert all(value == 0 for value in counts.values())
    assert counts["import_runs"] == 0

    # Application : un seul ImportRun failed avec error, aucune donnée.
    code, out, err = _run(database, [malformed], clubs, apply=True)
    assert code == 1
    assert "Statut : failed" in out
    assert "Erreur" in err
    counts = _counts(database["url"])
    assert counts["import_runs"] == 1
    for table in (
        "competitions",
        "seasons",
        "clubs",
        "club_external_ids",
        "club_competitions",
        "matches",
        "match_external_ids",
    ):
        assert counts[table] == 0, table
    run = _last_run(database["url"])
    assert run.status == "failed"
    assert "JSON invalide" in run.report["error"]
    assert run.report["rows_read"] == 0
    assert run.report["rows_rejected"] == 0
    for key in ("rows_accepted", "created", "updated", "unchanged", "attached"):
        assert run.report[key] == 0, key


# ---------------------------------------------------------------------------
# 15. Non-régression : verrou status conserve FINISHED et les scores
# ---------------------------------------------------------------------------


def test_verrou_status_conserve_finished_et_scores(database, tmp_path):
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    score={"ft": [2, 1], "ht": [1, 0]},
                )
            ],
            "Matchday 3",
        ),
    )
    assert _run(database, [json_path], clubs, apply=True)[0] == 0

    with _session(database["url"]) as session:
        match = session.scalars(select(db.Match)).one()
        match.locked_fields = ["status"]
        session.commit()

    _write_json(
        json_path,
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    score={"ft": [3, 0], "ht": [1, 0]},
                    status="canceled",
                )
            ],
            "Matchday 3",
        ),
    )
    code, _, err = _run(database, [json_path], clubs, apply=True)
    assert code == 0
    assert err == ""

    with _session(database["url"]) as session:
        match = session.scalars(select(db.Match)).one()
        assert match.status == "FINISHED"  # statut verrouillé conservé
        assert match.home_score == 2  # scores non effacés
        assert match.away_score == 1
        assert match.home_ht_score == 1
        assert match.away_ht_score == 0
        assert match.locked_fields == ["status"]

    run = _last_run(database["url"])
    assert run.status == "completed"
    assert run.report["created"] == 0
    assert run.report["updated"] == 0
    assert run.report["unchanged"] == 1


# ---------------------------------------------------------------------------
# 16. Non-régression : compteurs remis à zéro quand un fichier est rejeté
# ---------------------------------------------------------------------------


def test_compteurs_fichier_rejete_remis_a_zero_et_aucune_donnee(database, tmp_path):
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    score={"ft": [1, 0]},
                ),
                _match(
                    "Paris SG",
                    "Club Inconnu",
                    score={"ft": [1, 0]},
                ),
            ],
            "Matchday 1",
        ),
    )
    code, out, _ = _run(database, [json_path], clubs, apply=True)
    assert code == 1
    assert "Statut : failed" in out

    counts = _counts(database["url"])
    for table in (
        "competitions",
        "seasons",
        "clubs",
        "club_external_ids",
        "club_competitions",
        "matches",
        "match_external_ids",
    ):
        assert counts[table] == 0, table
    assert counts["import_runs"] == 1

    run = _last_run(database["url"])
    assert run.status == "failed"
    assert run.rows_total == 2
    assert run.rows_accepted == 0
    assert run.rows_rejected == 1

    report = run.report
    assert report["status"] == "failed"
    assert report["rows_read"] == 2
    assert report["rows_rejected"] == 1
    for key in ("rows_accepted", "created", "updated", "unchanged", "attached"):
        assert report[key] == 0, key
    assert any(
        "club inconnu" in item["reason"] for item in report["rejected"]
    )


# ---------------------------------------------------------------------------
# 17. DB-06b : fenêtre de saison, cohérence mi-temps/score, clubs le même jour
# ---------------------------------------------------------------------------

MULTI_CLUBS = {
    "Paris SG": ("Paris Saint-Germain", "France"),
    "Marseille": ("Olympique de Marseille", "France"),
    "Lyon": ("Olympique Lyonnais", "France"),
    "Lille": ("Lille OSC", "France"),
}

DATA_TABLES = (
    "competitions",
    "seasons",
    "clubs",
    "club_external_ids",
    "club_competitions",
    "matches",
    "match_external_ids",
    "match_team_stats",
)


def _assert_no_data_tables_written(url: str) -> None:
    counts = _counts(url)
    for table in DATA_TABLES:
        assert counts[table] == 0, table


# --- Fenêtre de saison : [01/07/season, 31/08/season+1] inclus -------------


@pytest.mark.parametrize(
    "bad_date",
    [
        "2024-08-15",  # saison précédente
        "2025-06-30",  # veille de la borne basse
        "2026-09-01",  # lendemain de la borne haute
        "2026-09-02",  # saison suivante
    ],
)
def test_date_hors_saison_rejette_tout_le_fichier_sans_ecriture(
    database, tmp_path, bad_date
):
    clubs = _clubs_file(tmp_path / "clubs.csv", MULTI_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    date_value="2025-08-16",
                    score={"ft": [1, 0], "ht": [0, 0]},
                ),
                _match(
                    "Lyon",
                    "Lille",
                    date_value=bad_date,
                    score={"ft": [2, 2], "ht": [1, 1]},
                ),
            ],
            "Matchday 1",
        ),
    )

    # Simulation : aucun rejet silencieux, aucune écriture.
    code, out, err = _run(database, [json_path], clubs, apply=False)
    assert code == 1
    assert err == ""
    assert "Statut : failed" in out
    assert "date hors saison" in out
    counts = _counts(database["url"])
    assert all(value == 0 for value in counts.values())
    assert counts["import_runs"] == 0

    # Application : le fichier entier est annulé (même le match valide),
    # seul l'ImportRun failed est enregistré.
    code, out, err = _run(database, [json_path], clubs, apply=True)
    assert code == 1
    assert err == ""
    assert "Statut : failed" in out
    assert "date hors saison" in out
    _assert_no_data_tables_written(database["url"])
    assert _counts(database["url"])["import_runs"] == 1

    run = _last_run(database["url"])
    assert run.status == "failed"
    assert run.rows_total == 2
    assert run.rows_accepted == 0
    assert run.rows_rejected == 1
    rejected = run.report["rejected"]
    assert len(rejected) == 1
    assert rejected[0]["line"] == 2
    assert "date hors saison" in rejected[0]["reason"]


def test_bornes_de_saison_incluses_acceptees(database, tmp_path):
    clubs = _clubs_file(tmp_path / "clubs.csv", MULTI_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    date_value="2025-07-01",
                    score={"ft": [1, 0], "ht": [0, 0]},
                ),
                _match(
                    "Lyon",
                    "Lille",
                    date_value="2026-08-31",
                    score={"ft": [0, 0], "ht": [0, 0]},
                ),
            ],
            "Matchday 1",
        ),
    )

    code, out, err = _run(database, [json_path], clubs, apply=True)
    assert code == 0
    assert err == ""
    assert "Statut : completed" in out
    assert "date hors saison" not in out

    run = _last_run(database["url"])
    assert run.status == "completed"
    assert run.report["created"] == 2
    assert run.report["rows_rejected"] == 0

    with _session(database["url"]) as session:
        matches = session.scalars(
            select(db.Match).order_by(db.Match.match_date)
        ).all()
        assert [match.match_date for match in matches] == [
            date(2025, 7, 1),
            date(2026, 8, 31),
        ]
        assert all(match.season_id == matches[0].season_id for match in matches)


# --- Cohérence mi-temps / score final --------------------------------------


@pytest.mark.parametrize(
    "ft,ht",
    [
        ([1, 0], [2, 0]),  # mi-temps domicile > score final domicile
        ([2, 1], [0, 2]),  # mi-temps extérieur > score final extérieur
    ],
)
def test_mi_temps_superieure_au_score_final_rejette_tout_le_fichier(
    database, tmp_path, ft, ht
):
    clubs = _clubs_file(tmp_path / "clubs.csv", MULTI_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    date_value="2025-08-16",
                    score={"ft": [1, 0], "ht": [0, 0]},
                ),
                _match(
                    "Lyon",
                    "Lille",
                    date_value="2025-08-17",
                    score={"ft": ft, "ht": ht},
                ),
            ],
            "Matchday 1",
        ),
    )

    code, out, err = _run(database, [json_path], clubs, apply=True)
    assert code == 1
    assert err == ""
    assert "Statut : failed" in out
    assert "mi-temps supérieure au score final" in out
    _assert_no_data_tables_written(database["url"])
    assert _counts(database["url"])["import_runs"] == 1

    run = _last_run(database["url"])
    assert run.status == "failed"
    assert run.report["rows_rejected"] == 1
    rejected = run.report["rejected"]
    assert len(rejected) == 1
    assert rejected[0]["line"] == 2
    assert "mi-temps supérieure au score final" in rejected[0]["reason"]


def test_mi_temps_egale_score_final_acceptee(database, tmp_path):
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    date_value="2025-08-16",
                    score={"ft": [2, 1], "ht": [2, 1]},
                )
            ],
            "Matchday 1",
        ),
    )

    code, out, err = _run(database, [json_path], clubs, apply=True)
    assert code == 0
    assert err == ""
    assert "Statut : completed" in out

    run = _last_run(database["url"])
    assert run.status == "completed"
    assert run.report["created"] == 1
    assert run.report["rows_rejected"] == 0

    with _session(database["url"]) as session:
        match = session.scalars(select(db.Match)).one()
        assert (match.home_score, match.away_score) == (2, 1)
        assert (match.home_ht_score, match.away_ht_score) == (2, 1)


# --- Un club ne joue pas deux fois le même jour ----------------------------


def test_conflit_dans_le_meme_fichier_rejette_et_annule_sans_ecriture(
    database, tmp_path
):
    clubs = _clubs_file(tmp_path / "clubs.csv", MULTI_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    date_value="2025-08-16",
                    score={"ft": [1, 0], "ht": [0, 0]},
                ),
                _match(
                    "Paris SG",
                    "Lyon",
                    date_value="2025-08-16",
                    score={"ft": [2, 1], "ht": [1, 0]},
                ),
            ],
            "Matchday 1",
        ),
    )

    code, out, err = _run(database, [json_path], clubs, apply=True)
    assert code == 1
    assert err == ""
    assert "Statut : failed" in out
    assert "club jouant deux fois le même jour" in out
    _assert_no_data_tables_written(database["url"])
    assert _counts(database["url"])["import_runs"] == 1

    run = _last_run(database["url"])
    assert run.status == "failed"
    assert run.report["rows_rejected"] == 1
    rejected = run.report["rejected"]
    assert len(rejected) == 1
    assert rejected[0]["line"] == 2
    assert "club jouant deux fois le même jour" in rejected[0]["reason"]


def test_conflit_contre_un_match_existant_de_la_meme_saison(database, tmp_path):
    _seed_other_source_match(
        database["url"], match_date=date(2025, 8, 16), status="FINISHED"
    )
    before = _counts(database["url"])
    clubs = _clubs_file(tmp_path / "clubs.csv", MULTI_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Lyon",
                    "Lille",
                    date_value="2025-08-17",
                    score={"ft": [1, 0], "ht": [0, 0]},
                ),
                _match(
                    "Paris SG",
                    "Lyon",
                    date_value="2025-08-16",
                    score={"ft": [2, 1], "ht": [1, 0]},
                ),
            ],
            "Matchday 1",
        ),
    )

    code, out, err = _run(database, [json_path], clubs, apply=True)
    assert code == 1
    assert err == ""
    assert "Statut : failed" in out
    assert "club jouant deux fois le même jour" in out

    after = _counts(database["url"])
    assert after["import_runs"] == before["import_runs"] + 1
    for table in DATA_TABLES:
        assert after[table] == before[table], table

    run = _last_run(database["url"])
    assert run.status == "failed"
    assert run.report["rejected"] == [
        {"line": 2, "reason": "club jouant deux fois le même jour"}
    ]


def test_match_cancelled_en_base_ignore_pour_le_conflit(database, tmp_path):
    _seed_other_source_match(
        database["url"], match_date=date(2025, 8, 16), status="CANCELLED"
    )
    clubs = _clubs_file(tmp_path / "clubs.csv", MULTI_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Lyon",
                    date_value="2025-08-16",
                    score={"ft": [2, 1], "ht": [1, 0]},
                )
            ],
            "Matchday 1",
        ),
    )

    code, out, err = _run(database, [json_path], clubs, apply=True)
    assert code == 0
    assert err == ""
    assert "Statut : completed" in out
    assert "club jouant deux fois le même jour" not in out

    run = _last_run(database["url"])
    assert run.status == "completed"
    assert run.report["created"] == 1
    assert run.report["rows_rejected"] == 0

    with _session(database["url"]) as session:
        matches = session.scalars(select(db.Match).order_by(db.Match.id)).all()
        assert len(matches) == 2
        assert [match.status for match in matches] == ["CANCELLED", "FINISHED"]


@pytest.mark.parametrize("cancelled_first", [True, False])
def test_match_cancelled_dans_le_fichier_ignore_pour_le_conflit(
    database, tmp_path, cancelled_first
):
    clubs = _clubs_file(tmp_path / "clubs.csv", MULTI_CLUBS)
    cancelled = _match(
        "Paris SG",
        "Marseille",
        date_value="2025-08-16",
        score={"ft": [1, 0], "ht": [0, 0]},
        status="canceled",
    )
    finished = _match(
        "Paris SG",
        "Lyon",
        date_value="2025-08-16",
        score={"ft": [2, 1], "ht": [1, 0]},
    )
    entries = [cancelled, finished] if cancelled_first else [finished, cancelled]
    json_path = _write_json(
        tmp_path / "fr.1.json", _openfootball_rounds(entries, "Matchday 1")
    )

    code, out, err = _run(database, [json_path], clubs, apply=True)
    assert code == 0
    assert err == ""
    assert "Statut : completed" in out
    assert "club jouant deux fois le même jour" not in out

    run = _last_run(database["url"])
    assert run.status == "completed"
    assert run.report["created"] == 2
    assert run.report["rows_rejected"] == 0

    with _session(database["url"]) as session:
        matches = session.scalars(select(db.Match).order_by(db.Match.id)).all()
        assert len(matches) == 2
        assert sorted(match.status for match in matches) == [
            "CANCELLED",
            "FINISHED",
        ]


def test_reimport_du_meme_fichier_sans_faux_conflit(database, tmp_path):
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    date_value="2025-08-16",
                    score={"ft": [2, 1], "ht": [1, 0]},
                )
            ],
            "Matchday 3",
        ),
    )
    assert _run(database, [json_path], clubs, apply=True)[0] == 0

    code, out, err = _run(database, [json_path], clubs, apply=True)
    assert code == 0
    assert err == ""
    assert "Statut : completed" in out
    assert "club jouant deux fois le même jour" not in out

    run = _last_run(database["url"])
    assert run.status == "completed"
    assert run.report["unchanged"] == 1
    assert run.report["created"] == 0
    assert run.report["updated"] == 0
    assert run.report["rows_rejected"] == 0

    with _session(database["url"]) as session:
        assert len(session.scalars(select(db.Match)).all()) == 1


def test_rattachement_autre_source_meme_jour_sans_faux_conflit(
    database, tmp_path
):
    match_id = _seed_other_source_match(
        database["url"], match_date=date(2025, 8, 16)
    )
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    date_value="2025-08-16",
                    score={"ft": [2, 1], "ht": [1, 0]},
                )
            ],
            "Matchday 4",
        ),
    )

    code, out, err = _run(database, [json_path], clubs, apply=True)
    assert code == 0
    assert err == ""
    assert "Statut : completed" in out
    assert "club jouant deux fois le même jour" not in out

    run = _last_run(database["url"])
    assert run.status == "completed"
    assert run.report["attached"] == 1
    assert run.report["created"] == 0
    assert run.report["rows_rejected"] == 0

    with _session(database["url"]) as session:
        matches = session.scalars(select(db.Match)).all()
        assert len(matches) == 1
        assert matches[0].id == match_id
        assert matches[0].source == "other-source"


def test_match_d_une_autre_saison_en_base_sans_faux_conflit(database, tmp_path):
    _seed_other_source_match(
        database["url"],
        match_date=date(2025, 8, 16),
        status="FINISHED",
        season_start=2024,
    )
    clubs = _clubs_file(tmp_path / "clubs.csv", FR_CLUBS)
    json_path = _write_json(
        tmp_path / "fr.1.json",
        _openfootball_rounds(
            [
                _match(
                    "Paris SG",
                    "Marseille",
                    date_value="2025-08-16",
                    score={"ft": [2, 1], "ht": [1, 0]},
                )
            ],
            "Matchday 1",
        ),
    )

    code, out, err = _run(database, [json_path], clubs, apply=True)
    assert code == 0
    assert err == ""
    assert "Statut : completed" in out
    assert "club jouant deux fois le même jour" not in out

    run = _last_run(database["url"])
    assert run.status == "completed"
    assert run.report["created"] == 1
    assert run.report["rows_rejected"] == 0

    with _session(database["url"]) as session:
        matches = session.scalars(select(db.Match).order_by(db.Match.id)).all()
        assert len(matches) == 2
        assert {match.season_id for match in matches} == {
            season.id for season in session.scalars(select(db.Season)).all()
        }
        assert len(session.scalars(select(db.Season)).all()) == 2
