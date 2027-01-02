"""Tests e2e Playwright — parcours Pitchside (FR/AR, 320/1280).

Aucune requête ne sort vers la vraie API football-data.org : toutes les
routes /api/** sont simulées, les requêtes externes sont bloquées et
signalées. Les tests n'écrivent jamais dans le code de l'application ; un
test préfixé ``test_bug_`` documente un défaut constaté (il échoue tant que
le code source n'est pas corrigé).
"""

from __future__ import annotations

import json
import re
import sys
import threading
import time
from datetime import date, datetime, time as dtime, timedelta, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import sync_playwright  # noqa: E402

pytestmark = pytest.mark.e2e

REPO_ROOT = Path(__file__).resolve().parents[2]
# Le fuseau de référence est UTC (defaultSettings() de js/app.js renvoie
# timeZone: "UTC"). `timezone.utc` suffit ; on évite `zoneinfo` dont la base
# IANA n'est pas toujours livrée sous Windows.
TZ = timezone.utc
LANGS = ("fr", "ar")
WIDTHS = (320, 1280)

DEFAULTS = {
    "v": 1,
    "compOrder": [],
    "favFirst": False,
    "ticker": True,
    "tickerSpeed": "normal",
    "spoiler": False,
}

TEXT = {
    "fr": {
        "home.api.server": "Erreur du serveur. Réessaie dans un instant.",
        "home.api.client": "Requête refusée par le serveur.",
        "match.api.server": "Erreur du serveur. Réessaie dans un instant.",
        "fixtures.error": "Impossible de charger les rencontres.",
        "fixtures.retry": "Réessayer",
        "fixtures.yesterday": "Hier",
        "fixtures.today": "Aujourd'hui",
        "fixtures.tomorrow": "Demain",
        "fixtures.dayEmpty": "Aucune rencontre ce jour-là.",
        "spoiler.hiddenScore": "Score masqué",
        "spoiler.reveal": "Afficher le score",
        "spoiler.hide": "Masquer le score",
        "ticker.pause": "Mettre en pause le défilement",
        "ticker.resume": "Reprendre le défilement",
        "match.unavailable": "Match indisponible pour le moment.",
        "match.notFound": "Match introuvable.",
        "match.retry": "Réessayer",
        "h2h.error": "Impossible de charger les confrontations.",
        "h2h.empty": "Aucune confrontation disponible",
        "h2h.retry": "Réessayer",
        "best.title": "Plus gros résultat parmi les confrontations disponibles",
        "team.retry": "Réessayer",
        "results.error": "Impossible de charger les résultats.",
        "settings.resetDone": "Réglages réinitialisés.",
        "pl.name": "Premier League",
        "fl1.name": "Ligue 1",
    },
    "ar": {
        # app.js (accueil) : traduction AR de api.server différente de match.js/team.js
        "home.api.server": "خطأ في الخادم. أعد المحاولة بعد قليل.",
        "home.api.client": "رفض الخادم الطلب.",
        "match.api.server": "خطأ في الخادم. حاول مجددًا بعد قليل.",
        "fixtures.error": "تعذّر تحميل المباريات.",
        "fixtures.retry": "إعادة المحاولة",
        "fixtures.yesterday": "أمس",
        "fixtures.today": "اليوم",
        "fixtures.tomorrow": "غدًا",
        "fixtures.dayEmpty": "لا توجد مباريات في هذا اليوم.",
        "spoiler.hiddenScore": "النتيجة مخفية",
        "spoiler.reveal": "إظهار النتيجة",
        "spoiler.hide": "إخفاء النتيجة",
        "ticker.pause": "إيقاف التمرير مؤقتًا",
        "ticker.resume": "استئناف التمرير",
        "match.unavailable": "المباراة غير متاحة حاليًا.",
        "match.notFound": "المباراة غير موجودة.",
        "match.retry": "إعادة المحاولة",
        "h2h.error": "تعذّر تحميل المواجهات المباشرة.",
        "h2h.empty": "لا توجد مواجهات مباشرة متاحة",
        "h2h.retry": "إعادة المحاولة",
        "best.title": "أكبر نتيجة من بين المواجهات المباشرة المتاحة",
        "team.retry": "إعادة المحاولة",
        "results.error": "تعذّر تحميل النتائج.",
        "settings.resetDone": "تمت إعادة تعيين الإعدادات.",
        "pl.name": "الدوري الإنجليزي الممتاز",
        "fl1.name": "الدوري الفرنسي",
    },
}

STATUS_LABELS = {
    "fr": {"FINISHED": "Terminé", "IN_PLAY": "En direct", "SCHEDULED": "À venir"},
    "ar": {"FINISHED": "انتهت", "IN_PLAY": "مباشر", "SCHEDULED": "قادمة"},
}

LEAGUE_NAMES = {
    "PL": {"fr": "Premier League", "ar": "الدوري الإنجليزي الممتاز"},
    "FL1": {"fr": "Ligue 1", "ar": "الدوري الفرنسي"},
}

# Identifiants fictifs volontairement ABSENTS de js/club-names.js (801-824,
# 65/66 exceptés) : les noms reçus doivent rester inchangés en repli.
# Les clubs 65 (Manchester City) et 66 (Manchester United) sont de vrais
# identifiants présents dans js/club-names.js, utilisés pour tester la
# résolution des noms d'usage.
CLUBS = [
    (801, "Arsenal", "England"),
    (802, "Chelsea", "England"),
    (803, "Liverpool", "England"),
    (804, "Manchester City", "England"),
    (805, "Manchester United", "England"),
    (806, "Tottenham Hotspur", "England"),
    (807, "Newcastle United", "England"),
    (808, "Brighton & Hove Albion", "England"),
    (809, "West Ham United", "England"),
    (810, "Wolverhampton Wanderers", "England"),
    (811, "Nottingham Forest", "England"),
    (812, "Crystal Palace", "England"),
    (813, "Aston Villa", "England"),
    (814, "Everton", "England"),
    (815, "Fulham", "England"),
    (816, "Brentford", "England"),
    (817, "Paris Saint-Germain", "France"),
    (818, "Olympique de Marseille", "France"),
    (819, "Olympique Lyonnais", "France"),
    (820, "AS Monaco", "France"),
    (821, "LOSC Lille", "France"),
    (822, "Stade Rennais", "France"),
    (823, "RC Lens", "France"),
    (824, "OGC Nice", "France"),
    (65, "Manchester City", "England"),
    (66, "Manchester United", "England"),
]
CLUB_BY_ID = {cid: (name, country) for cid, name, country in CLUBS}

# (id, heure, statut, domicile_id, extérieur_id, score_dom, score_ext, code, minute)
TODAY_MATCHES = [
    (9001, "13:30", "FINISHED", 801, 802, 2, 1, "PL", None),
    (9002, "16:00", "FINISHED", 803, 804, 3, 1, "PL", None),
    (9003, "18:00", "IN_PLAY", 805, 806, 0, 0, "PL", 67),
    (9004, "20:00", "SCHEDULED", 807, 808, None, None, "PL", None),
    (9005, "15:00", "FINISHED", 809, 810, 1, 2, "PL", None),
    (9006, "17:30", "SCHEDULED", 811, 812, None, None, "PL", None),
    (9007, "14:00", "FINISHED", 813, 814, 4, 0, "PL", None),
    (9008, "19:00", "IN_PLAY", 815, 816, 0, 1, "PL", 23),
    # Vrais identifiants football-data.org : Manchester United (66) contre
    # Manchester City (65), résolus par js/club-names.js. Placé dans le bloc
    # PL pour conserver l'ordre d'affichage groupé par compétition.
    (9013, "22:00", "SCHEDULED", 66, 65, None, None, "PL", None),
    (9009, "21:00", "FINISHED", 817, 818, 3, 0, "FL1", None),
    (9010, "20:45", "SCHEDULED", 819, 820, None, None, "FL1", None),
    (9011, "17:00", "FINISHED", 821, 822, 2, 2, "FL1", None),
    (9012, "18:30", "IN_PLAY", 823, 824, 1, 0, "FL1", 55),
]
YESTERDAY_MATCHES = [
    (9101, "18:00", "FINISHED", 801, 803, 1, 0, "PL", None),
    (9102, "20:00", "FINISHED", 802, 804, 2, 2, "PL", None),
    (9103, "21:00", "FINISHED", 817, 819, 4, 1, "FL1", None),
]
TOMORROW_MATCHES = [
    (9201, "18:00", "SCHEDULED", 814, 815, None, None, "PL", None),
    (9202, "20:00", "SCHEDULED", 816, 813, None, None, "PL", None),
    (9203, "21:00", "SCHEDULED", 824, 818, None, None, "FL1", None),
]

STANDINGS_CODES = ("PL", "FL1", "PD", "BL1", "SA", "DED")


class Dataset:
    """Données simulées datées relativement à aujourd'hui (UTC).

    « Aujourd'hui » est aligné sur l'horloge du NAVIGATEUR (``Intl`` avec
    ``timeZone: "UTC"``, celui que lit l'application via ``defaultSettings()``)
    par ``sync_to()``, appelé avant la première requête /api/scores. Le dataset
    Python et le navigateur partagent ainsi la même date civile, indépendamment
    de l'heure absolue à laquelle la session démarre.
    """

    def __init__(self, today: date | None = None) -> None:
        now = datetime.now(TZ)
        self.updated_at = now.replace(microsecond=0).isoformat()
        self.synced = today is not None
        self._build(today if today is not None else now.date())

    def _build(self, today: date) -> None:
        self.today = today
        self.yesterday = today - timedelta(days=1)
        self.tomorrow = today + timedelta(days=1)
        self.day_minus2 = today - timedelta(days=2)
        self.day_plus2 = today + timedelta(days=2)

        self.day_dates = {
            "yesterday": self.yesterday,
            "today": self.today,
            "tomorrow": self.tomorrow,
        }
        self.rows_by_day = {
            "yesterday": self._make_rows(self.yesterday, YESTERDAY_MATCHES),
            "today": self._make_rows(self.today, TODAY_MATCHES),
            "tomorrow": self._make_rows(self.tomorrow, TOMORROW_MATCHES),
        }
        self.all_rows = [
            row
            for key in ("yesterday", "today", "tomorrow")
            for row in self.rows_by_day[key]
        ]
        self.rows_by_id = {int(row["id"]): row for row in self.all_rows}
        self.ids_by_day = {
            key: [int(row["id"]) for row in rows]
            for key, rows in self.rows_by_day.items()
        }
        self.all_today_ids = self.ids_by_day["today"]
        self.pl_today_ids = [
            int(r["id"]) for r in self.rows_by_day["today"]
            if r["competition_code"] == "PL"
        ]
        self.fl1_today_ids = [
            int(r["id"]) for r in self.rows_by_day["today"]
            if r["competition_code"] == "FL1"
        ]
        self.h2h_rows = self._make_h2h()
        self.results_rows = self._make_results()

    def sync_to(self, browser_today: str) -> None:
        """Aligne le dataset sur le « aujourd'hui » du navigateur (YYYY-MM-DD)."""
        target = date.fromisoformat(browser_today)
        if target != self.today:
            self._build(target)
        self.synced = True

    @staticmethod
    def _make_rows(day, specs):
        rows = []
        for mid, hm, status, home_id, away_id, hs, as_, code, elapsed in specs:
            dt = datetime.combine(
                day, dtime(int(hm[:2]), int(hm[3:])), tzinfo=TZ
            )
            rows.append(
                {
                    "id": mid,
                    "match_date": day.isoformat(),
                    "match_time": hm,
                    "date": dt.isoformat(),
                    "timestamp": int(dt.timestamp()),
                    "status": status,
                    "elapsed": elapsed,
                    "competition": LEAGUE_NAMES[code]["fr"],
                    "competition_code": code,
                    "home_team": CLUB_BY_ID[home_id][0],
                    "away_team": CLUB_BY_ID[away_id][0],
                    "home_team_id": home_id,
                    "away_team_id": away_id,
                    "home_score": hs,
                    "away_score": as_,
                    "home_logo": None,
                    "away_logo": None,
                }
            )
        return rows

    def _h2h_match(self, mid, days_ago, status, hs, as_, home_id=801, away_id=802):
        day = self.today - timedelta(days=days_ago)
        dt = datetime.combine(day, dtime(18, 0), tzinfo=TZ)
        return {
            "id": mid,
            "date": dt.isoformat(),
            "timestamp": int(dt.timestamp()),
            "status": status,
            "competition": "Premier League",
            "competition_code": "PL",
            "home_team": CLUB_BY_ID[home_id][0],
            "away_team": CLUB_BY_ID[away_id][0],
            "home_team_id": home_id,
            "away_team_id": away_id,
            "home_score": hs,
            "away_score": as_,
            "home_logo": None,
            "away_logo": None,
        }

    def _make_h2h(self):
        return [
            self._h2h_match(8001, 20, "FINISHED", 3, 0),          # plus gros écart
            self._h2h_match(8002, 10, "FINISHED", 1, 1),          # le plus récent
            self._h2h_match(8003, 30, "FINISHED", 2, 2),
            self._h2h_match(8004, 40, "FINISHED", 0, 2, home_id=802, away_id=801),
            self._h2h_match(8005, -3, "SCHEDULED", None, None),   # à venir : filtré
            self._h2h_match(9001, 1, "FINISHED", 2, 1),           # match courant : exclu
            self._h2h_match(8001, 20, "FINISHED", 3, 0),          # doublon : exclu
            "not-a-match",                                        # non-objet : ignoré
        ]

    def _make_results(self):
        """4 résultats terminés du club 801, datés relativement à today().

        2 à domicile (8101, 8103) et 2 à l'extérieur (8102, 8104), scores
        distincts pour vérifier l'anti-spoiler sans ambiguïté.
        """
        specs = [
            (8101, 2, "18:30", 801, 803, 3, 1),
            (8102, 5, "20:00", 802, 801, 0, 2),
            (8103, 9, "15:00", 801, 804, 1, 0),
            (8104, 14, "17:00", 805, 801, 2, 2),
        ]
        rows = []
        for mid, days_ago, hm, home_id, away_id, hs, as_ in specs:
            day = self.today - timedelta(days=days_ago)
            dt = datetime.combine(day, dtime(int(hm[:2]), int(hm[3:])), tzinfo=TZ)
            rows.append(
                {
                    "id": mid,
                    "match_date": day.isoformat(),
                    "match_time": hm,
                    "date": dt.isoformat(),
                    "timestamp": int(dt.timestamp()),
                    "status": "FINISHED",
                    "elapsed": None,
                    "competition": LEAGUE_NAMES["PL"]["fr"],
                    "competition_code": "PL",
                    "home_team": CLUB_BY_ID[home_id][0],
                    "away_team": CLUB_BY_ID[away_id][0],
                    "home_team_id": home_id,
                    "away_team_id": away_id,
                    "home_score": hs,
                    "away_score": as_,
                    "home_logo": None,
                    "away_logo": None,
                }
            )
        rows.sort(key=lambda row: row["timestamp"], reverse=True)
        return rows

    @staticmethod
    def localize_row(row, lang):
        if not isinstance(row, dict):
            return row
        lang = lang if lang in ("fr", "ar") else "fr"
        out = dict(row)
        status = str(out.get("status", "")).upper()
        out["status_label"] = STATUS_LABELS[lang].get(status, status)
        code = out.get("competition_code")
        if code in LEAGUE_NAMES:
            out["competition"] = LEAGUE_NAMES[code][lang]
        return out

    def fixture_payload(self, match_id, lang):
        row = self.rows_by_id.get(match_id)
        if row is None:
            return None
        payload = self.localize_row(row, lang)
        payload["venue"] = "Emirates Stadium" if match_id == 9001 else "Stadium"
        payload["round"] = 18 if match_id == 9001 else 12
        return payload

    def h2h_payload(self, lang):
        return [
            self.localize_row(row, lang) if isinstance(row, dict) else row
            for row in self.h2h_rows
        ]

    def team_payload(self, team_id):
        club = CLUB_BY_ID.get(team_id)
        if club is None:
            return None
        name, country = club
        return {
            "id": team_id,
            "name": name,
            "short_name": name if len(name) <= 12 else name[:12].rstrip(),
            "country": country,
            "founded": 1886,
            "stadium": f"{name} Stadium",
            "colors": ["Red", "White"],
            "coach": "Coach Example",
            "coach_nationality": country,
            "website": None,
            "logo": None,
            "squad": [
                {"name": f"{name} Keeper", "position": "Goalkeeper", "nationality": country},
                {"name": f"{name} Defender", "position": "Defender", "nationality": country},
                {"name": f"{name} Forward", "position": "Forward", "nationality": country},
            ],
        }

    def team_matches(self, team_id):
        if team_id not in CLUB_BY_ID:
            return None
        name, _country = CLUB_BY_ID[team_id]
        opponent_id = 802 if team_id != 802 else 801
        opponent = CLUB_BY_ID[opponent_id][0]
        rows = []
        for index, offset in enumerate((3, 10)):
            day = self.today + timedelta(days=offset)
            dt = datetime.combine(day, dtime(20, 0), tzinfo=TZ)
            rows.append(
                {
                    "id": 9500 + (team_id % 100) * 10 + index,
                    "date": dt.isoformat(),
                    "timestamp": int(dt.timestamp()),
                    "status": "SCHEDULED",
                    "competition": "Premier League",
                    "competition_code": "PL",
                    "home_team": name,
                    "away_team": opponent,
                    "home_team_id": team_id,
                    "away_team_id": opponent_id,
                    "home_score": None,
                    "away_score": None,
                    "home_logo": None,
                    "away_logo": None,
                }
            )
        return rows

    def team_results(self, team_id, lang):
        """Derniers résultats localisés : None si équipe inconnue (→ 404).

        Seul le club 801 a des résultats simulés ; les autres clubs valides
        renvoient un tableau vide (aucun appel non simulé).
        """
        if team_id not in CLUB_BY_ID:
            return None
        if team_id != 801:
            return []
        rows = sorted(self.results_rows, key=lambda row: row["timestamp"], reverse=True)
        return [self.localize_row(row, lang) for row in rows]

    def standings_rows(self, code):
        # 4 clubs suffisent pour rendre une carte non vide ; ids valides.
        rows = []
        for index, (cid, name, _country) in enumerate(CLUBS[:4]):
            rows.append(
                {
                    "position": index + 1,
                    "team": name,
                    "team_id": cid,
                    "team_logo": None,
                    "played": 12,
                    "won": 8 - index,
                    "draw": 2,
                    "lost": 2 + index,
                    "goals_for": 24 - index,
                    "goals_against": 10 + index,
                    "goal_diff": 14 - 2 * index,
                    "points": 26 - index,
                }
            )
        return rows


class _QuietStaticHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002 - signature imposée
        pass


class _QuietThreadingHTTPServer(ThreadingHTTPServer):
    """Serveur statique de test : silencie les résets de connexion benignes
    (fermeture des contextes navigateur en fin de test) ; toute autre erreur
    reste visible."""

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


@pytest.fixture(scope="session")
def base_url():
    handler = partial(_QuietStaticHandler, directory=str(REPO_ROOT))
    server = _QuietThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}", port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture
def browser():
    """Un cycle de vie Playwright PAR test (portée fonction, pas session).

    L'API synchrone de Playwright pose un marqueur global de boucle
    « en cours d'exécution » après chaque appel synchrone
    (playwright/_impl/_greenlets.py, wait_for_future) et ne l'efface qu'à
    la mort du fibre de dispatch, c'est-à-dire à la sortie de
    ``sync_playwright()``. Tant que la fixture de session garde Playwright
    ouvert, ce marqueur subsiste et TOUS les tests pytest-asyncio
    ultérieurs de la session échouent sur
    ``RuntimeError: Runner.run() cannot be called from a running event loop``
    (tests backend). Avec une portée fonction, chaque test e2e referme
    ``sync_playwright()`` et le marqueur est nettoyé entre les fichiers.
    """
    with sync_playwright() as pw:
        try:
            instance = pw.chromium.launch(headless=True)
        except Exception as exc:  # Chromium non installé
            message = str(exc)
            if "Executable doesn't exist" in message or "playwright install" in message.lower():
                pytest.skip(
                    "Chromium Playwright absent — lancer "
                    "`python -m playwright install chromium` pour exécuter les tests e2e."
                )
            raise
        try:
            yield instance
        finally:
            instance.close()


@pytest.fixture(scope="session")
def dataset():
    return Dataset()


def _error_payload(status):
    if status == 429:
        return {"detail": {"code": "RATE_LIMITED", "message": "Too many requests"}}
    if status == 404:
        return {"detail": "Not found"}
    return {"detail": "Service unavailable"}


class ApiRecorder:
    """Sert de handler de routage : mocks /api/**, bloque le reste, journalise."""

    def __init__(self, ds: Dataset, static_port: int) -> None:
        self.ds = ds
        self.static_port = static_port
        self.log = []          # {method, path, query, url}
        self.unmocked = []
        self.external = []
        # Pannes injectées (un "once" est consommé à la première requête)
        self.scores_status = None
        self.scores_fail_once = None
        # Liste de rencontres imposée par un test (remplace celles du dataset).
        self.scores_rows = None
        self.fixture_status = None
        self.fixture_fail_once = None
        self.h2h_status = None
        self.h2h_fail_once = None
        self.team_status = None
        self.team_fail_once = None
        self.results_status = None
        self.results_fail_once = None
        self.h2h_empty = False

    # --- journal ---------------------------------------------------------
    def requests_for(self, path):
        return [entry for entry in self.log if entry["path"] == path]

    def count(self, path):
        return len(self.requests_for(path))

    # --- routage ---------------------------------------------------------
    def handler(self, route, request):
        url = request.url
        parsed = urlparse(url)
        scheme = parsed.scheme
        if scheme in ("data", "blob", "about"):
            route.continue_()
            return
        host = parsed.hostname or ""
        port = parsed.port
        if scheme == "http" and host == "127.0.0.1" and port == self.static_port:
            route.continue_()
            return
        if scheme == "http" and host in ("localhost", "127.0.0.1") and port == 8000:
            self._handle_api(route, request, parsed)
            return
        # Tout le reste est externe : bloqué et signalé (le test échouera).
        self.external.append(url)
        route.abort()

    def _handle_api(self, route, request, parsed):
        qs = parse_qs(parsed.query)
        path = parsed.path
        self.log.append(
            {
                "method": request.method,
                "path": path,
                "query": qs,
                "url": request.url,
            }
        )
        lang = self._lang(qs)

        if path == "/api/scores":
            fail = self._fail("scores")
            if fail is not None:
                self._json(route, fail, _error_payload(fail))
                return
            source = self.ds.all_rows if self.scores_rows is None else self.scores_rows
            rows = [self.ds.localize_row(r, lang) for r in source]
            self._json(route, 200, {"scores": rows, "season": 2026})
            return

        match = re.fullmatch(r"/api/fixtures/(\d+)", path)
        if match:
            fail = self._fail("fixture")
            if fail is not None:
                self._json(route, fail, _error_payload(fail))
                return
            payload = self.ds.fixture_payload(int(match.group(1)), lang)
            if payload is None:
                self._json(route, 404, _error_payload(404))
            else:
                self._json(route, 200, payload)
            return

        match = re.fullmatch(r"/api/fixtures/(\d+)/h2h", path)
        if match:
            fail = self._fail("h2h")
            if fail is not None:
                self._json(route, fail, _error_payload(fail))
                return
            if self.h2h_empty or int(match.group(1)) != 9001:
                self._json(route, 200, [])
            else:
                self._json(route, 200, self.ds.h2h_payload(lang))
            return

        match = re.fullmatch(r"/api/teams/(\d+)", path)
        if match:
            fail = self._fail("team")
            if fail is not None:
                self._json(route, fail, _error_payload(fail))
                return
            payload = self.ds.team_payload(int(match.group(1)))
            if payload is None:
                self._json(route, 404, _error_payload(404))
            else:
                self._json(route, 200, payload)
            return

        match = re.fullmatch(r"/api/teams/(\d+)/matches", path)
        if match:
            payload = self.ds.team_matches(int(match.group(1)))
            if payload is None:
                self._json(route, 404, _error_payload(404))
            else:
                self._json(route, 200, payload)
            return

        match = re.fullmatch(r"/api/teams/(\d+)/results", path)
        if match:
            fail = self._fail("results")
            if fail is not None:
                self._json(route, fail, _error_payload(fail))
                return
            payload = self.ds.team_results(int(match.group(1)), lang)
            if payload is None:
                self._json(route, 404, _error_payload(404))
            else:
                self._json(route, 200, payload)
            return

        match = re.fullmatch(r"/api/standings/([A-Za-z0-9]+)", path)
        if match:
            code = match.group(1).upper()
            if code not in STANDINGS_CODES:
                self.unmocked.append(request.url)
                self._json(route, 500, {"detail": "unmocked standings code"})
                return
            self._json(
                route,
                200,
                {
                    "standings": self.ds.standings_rows(code),
                    "season": 2026,
                    "updated_at": self.ds.updated_at,
                },
            )
            return

        # Toute autre route /api/** est un appel non simulé : échec explicite.
        self.unmocked.append(request.url)
        self._json(route, 599, {"detail": "UNMOCKED_API"})

    def _fail(self, kind):
        once = getattr(self, f"{kind}_fail_once")
        if once is not None:
            setattr(self, f"{kind}_fail_once", None)
            return once
        return getattr(self, f"{kind}_status")

    @staticmethod
    def _lang(qs):
        value = (qs.get("lang") or ["fr"])[0]
        return value if value in ("fr", "en", "ar") else "fr"

    @staticmethod
    def _json(route, status, payload):
        headers = {
            "content-type": "application/json; charset=utf-8",
            "access-control-allow-origin": "*",
            "access-control-expose-headers": (
                "X-Pitchside-Updated-At, X-Pitchside-Poll-After, X-Pitchside-Cache"
            ),
            "cache-control": "no-store",
        }
        if status == 200:
            headers["X-Pitchside-Poll-After"] = "3600"
            headers["X-Pitchside-Updated-At"] = "2026-12-27T12:00:00+00:00"
            headers["X-Pitchside-Cache"] = "miss"
        if status == 429:
            headers["retry-after"] = "60"
        route.fulfill(
            status=status,
            headers=headers,
            body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        )


@pytest.fixture
def api(dataset, base_url):
    return ApiRecorder(dataset, base_url[1])


@pytest.fixture
def open_page(browser, base_url, dataset):
    base, _port = base_url
    contexts = []

    def _open(api, lang, width, path="/index.html", settings=None, frozen_at: datetime | None = None):
        context = browser.new_context(
            viewport={"width": width, "height": 900},
            locale="ar-MA" if lang == "ar" else "fr-FR",
            reduced_motion="no-preference",
        )
        # Langue préchargée via localStorage (comme un visiteur AR existant).
        context.add_init_script(
            "try{localStorage.setItem('pitchside.lang', %s);}catch(e){}"
            % json.dumps(lang)
        )
        # Réglages préchargés avant tout chargement de page (ex. timeZone pour
        # le test de fuseau horaire). Le site les lit au démarrage via
        # loadSettings() / defaultSettings().
        if settings is not None:
            context.add_init_script(
                "try{localStorage.setItem('pitchside.settings', %s);}catch(e){}"
                % json.dumps(settings)
            )
        context.route("**/*", api.handler)
        page = context.new_page()
        # Fige l'horloge du navigateur avant tout évaluation/goto pour que le
        # site voie l'heure figée dès le chargement et que le dataset soit
        # synchronisé sur la date figée.
        if frozen_at is not None:
            page.clock.install(time=frozen_at)
        # Marge confortable au-delà des attentes typiques (~1-2 s) : sous
        # charge CI, des waits de 6 s peuvent expirer de façon transitoire
        # (constaté) alors que l'application est correcte.
        page.set_default_timeout(15000)
        # Aligne le dataset sur la date civile « aujourd'hui » du navigateur
        # (Intl timeZone "UTC", le fuseau lu par l'application via
        # defaultSettings()) avant la première requête /api/scores. Le dataset
        # Python et le navigateur partagent ainsi la même date civile pour
        # chaque page ouverte. Voir la docstring de Dataset.
        app_today = page.evaluate(
            """() => {
                const parts = new Intl.DateTimeFormat("en-CA", {
                    timeZone: "UTC",
                    year: "numeric", month: "2-digit", day: "2-digit",
                }).formatToParts(new Date());
                const get = (t) => parts.find((p) => p.type === t)?.value ?? "";
                return `${get("year")}-${get("month")}-${get("day")}`;
            }"""
        )
        dataset.sync_to(app_today)
        logs = {"console_errors": [], "page_errors": []}
        page.on(
            "console",
            lambda msg: logs["console_errors"].append(msg.text)
            if msg.type == "error"
            else None,
        )
        page.on("pageerror", lambda exc: logs["page_errors"].append(str(exc)))
        contexts.append(context)
        page.goto(base + path, wait_until="load")
        return page, logs

    yield _open
    for context in contexts:
        try:
            context.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def visible_fixture_ids(page):
    return page.eval_on_selector_all(
        "#fixtures .match-row", "els => els.map(e => Number(e.dataset.matchId))"
    )


def wait_fixture_ids(page, expected_ids):
    page.wait_for_function(
        """(ids) => {
            const got = Array.from(document.querySelectorAll('#fixtures .match-row'))
                .map(e => Number(e.dataset.matchId));
            return JSON.stringify(got) === JSON.stringify(ids);
        }""",
        arg=expected_ids,
    )
    assert visible_fixture_ids(page) == expected_ids


def open_settings(page):
    page.click("#btn-settings")
    page.wait_for_function(
        "() => document.body.classList.contains('settings-open')"
        " && !document.getElementById('parametres').hidden"
    )


def wait_settings_closed(page):
    page.wait_for_function(
        "() => !document.body.classList.contains('settings-open')"
        " && document.getElementById('parametres').hidden"
    )


def wait_ribbon_visible(page):
    page.wait_for_selector("#scores-ribbon:not([hidden])")


def assert_page_ok(page, logs, api, lang, width=None, allow_resource_errors=False):
    """Contrôles transverses exigés pour chaque scénario."""
    assert not api.unmocked, f"Appels /api/ non simulés : {api.unmocked}"
    assert not api.external, f"Requêtes externes tentées (bloquées) : {api.external}"
    assert not logs["page_errors"], f"Erreurs JS non capturées : {logs['page_errors']}"
    console_errors = list(logs["console_errors"])
    if allow_resource_errors:
        console_errors = [
            message
            for message in console_errors
            if "Failed to load resource" not in message
            and "net::ERR_ABORTED" not in message
        ]
    assert not console_errors, f"Erreurs console inattendues : {console_errors}"

    html_lang, html_dir = page.evaluate(
        "() => [document.documentElement.lang, document.documentElement.dir]"
    )
    assert html_lang == lang, f"<html lang> = {html_lang!r}, attendu {lang!r}"
    assert html_dir == ("rtl" if lang == "ar" else "ltr"), (
        f"<html dir> = {html_dir!r} pour lang={lang!r}"
    )

    metrics = page.evaluate(
        """() => {
            const doc = document.documentElement;
            const body = document.body;
            return {
                scrollWidth: Math.max(doc.scrollWidth, body ? body.scrollWidth : 0),
                clientWidth: Math.max(doc.clientWidth, body ? body.clientWidth : 0),
                innerWidth: window.innerWidth,
            };
        }"""
    )
    assert metrics["scrollWidth"] <= metrics["clientWidth"] + 1, (
        f"Débordement horizontal (scrollWidth={metrics['scrollWidth']} > "
        f"clientWidth={metrics['clientWidth']}, viewport={width}, "
        f"innerWidth={metrics['innerWidth']})"
    )


# ---------------------------------------------------------------------------
# Accueil : onglets de jour + filtre compétition
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_home_day_tabs_and_comp_filter(open_page, api, dataset, lang, width):
    page, logs = open_page(api, lang, width, "/index.html")
    page.wait_for_selector("#fixtures .match-row")
    t = TEXT[lang]

    for day, key in (
        ("-1", "fixtures.yesterday"),
        ("0", "fixtures.today"),
        ("1", "fixtures.tomorrow"),
    ):
        label = page.locator(f'[data-action="day"][data-day="{day}"]').inner_text().strip()
        assert label == t[key]
    assert page.get_attribute('[data-action="day"][data-day="0"]', "aria-pressed") == "true"

    wait_fixture_ids(page, dataset.all_today_ids)

    # Une seule requête /api/scores au chargement, fenêtre today-2 → today+2.
    scores_calls = api.requests_for("/api/scores")
    assert len(scores_calls) == 1
    query = scores_calls[0]["query"]
    assert query.get("lang") == [lang]
    assert query.get("from") == [dataset.day_minus2.isoformat()]
    assert query.get("to") == [dataset.day_plus2.isoformat()]

    # Le bandeau montre toujours les 12 matchs d'aujourd'hui (pas le jour choisi).
    assert page.locator(
        "#scores-ribbon-list .score-pill:not(.score-pill--clone)"
    ).count() == len(dataset.all_today_ids)

    # Onglet Hier : données locales, aucune requête supplémentaire.
    page.click('[data-action="day"][data-day="-1"]')
    wait_fixture_ids(page, dataset.ids_by_day["yesterday"])
    assert page.get_attribute('[data-action="day"][data-day="-1"]', "aria-pressed") == "true"
    assert page.get_attribute('[data-action="day"][data-day="0"]', "aria-pressed") == "false"
    assert page.get_attribute('[data-action="day"][data-day="1"]', "aria-pressed") == "false"
    assert page.locator(
        "#scores-ribbon-list .score-pill:not(.score-pill--clone)"
    ).count() == len(dataset.all_today_ids)

    # Onglet Demain.
    page.click('[data-action="day"][data-day="1"]')
    wait_fixture_ids(page, dataset.ids_by_day["tomorrow"])
    assert page.get_attribute('[data-action="day"][data-day="1"]', "aria-pressed") == "true"

    # Retour Aujourd'hui.
    page.click('[data-action="day"][data-day="0"]')
    wait_fixture_ids(page, dataset.all_today_ids)

    # Filtre compétition : PL puis FL1 puis toutes.
    page.select_option("#comp-filter", "PL")
    wait_fixture_ids(page, dataset.pl_today_ids)
    headings = page.locator(
        "#fixtures .fixtures-card__comp-head .fixtures-card__comp"
    ).all_inner_texts()
    assert [h.strip() for h in headings] == [t["pl.name"]]

    page.select_option("#comp-filter", "FL1")
    wait_fixture_ids(page, dataset.fl1_today_ids)
    headings = page.locator(
        "#fixtures .fixtures-card__comp-head .fixtures-card__comp"
    ).all_inner_texts()
    assert [h.strip() for h in headings] == [t["fl1.name"]]

    # Filtre sans aucun match (CL absent des données simulées) : le code
    # affiche fixtures.dayEmpty (« aucune rencontre ce jour-là »). La clé
    # fixtures.compEmpty existe dans app.js mais n'est jamais utilisée
    # (observation signalée dans le rapport, pas un échec de ce test).
    page.select_option("#comp-filter", "CL")
    page.wait_for_function(
        "(txt) => document.querySelectorAll('#fixtures .match-row').length === 0"
        " && document.querySelector('#fixtures').textContent.includes(txt)",
        arg=t["fixtures.dayEmpty"],
    )
    assert page.locator("#fixtures .fixtures-card__state").inner_text().strip() == t[
        "fixtures.dayEmpty"
    ]

    page.select_option("#comp-filter", "")
    wait_fixture_ids(page, dataset.all_today_ids)
    assert api.count("/api/scores") == 1, "Changement de jour/filtre ne doit pas refetcher"

    assert_page_ok(page, logs, api, lang, width)


# ---------------------------------------------------------------------------
# Changement de fuseau sans rechargement (GMT+3)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_timezone_change_no_reload_riyadh(open_page, api, dataset, lang, width):
    """Changement de fuseau sans rechargement.

    Horloge figée à 12:00 UTC. Un seul match, à 23:30 UTC ce jour-là, sans
    match_date ni match_time (comme l'API réelle).
      - UTC : onglet Aujourd'hui, 23:30, présent dans le bandeau.
      - GMT+3 sans rechargement : Demain à 02:30, hors du bandeau.
    """
    special_id = 9014
    frozen = datetime(2026, 1, 2, 12, 0, 0, tzinfo=timezone.utc)
    kickoff = datetime(2026, 1, 2, 23, 30, 0, tzinfo=timezone.utc)
    api.scores_rows = [{
        "id": special_id,
        "date": kickoff.isoformat(),
        "status": "SCHEDULED",
        "elapsed": None,
        "competition": LEAGUE_NAMES["PL"]["fr"],
        "competition_code": "PL",
        "home_team": CLUB_BY_ID[801][0],
        "away_team": CLUB_BY_ID[802][0],
        "home_team_id": 801,
        "away_team_id": 802,
        "home_score": None,
        "away_score": None,
        "home_logo": None,
        "away_logo": None,
    }]
    pills = "#scores-ribbon-list .score-pill:not(.score-pill--clone)"

    page, logs = open_page(api, lang, width, "/index.html", frozen_at=frozen)
    row = page.locator(f'#fixtures .match-row[data-match-id="{special_id}"]')
    row.wait_for()
    assert row.locator(".match-row__score bdi").inner_text().strip() == "23:30"
    assert page.locator(pills).count() == 1

    page.evaluate("window.Pitchside.setSettings({timeZone: 'Etc/GMT-3'})")
    row.wait_for(state="detached")
    assert page.locator(pills).count() == 0

    page.click('[data-action="day"][data-day="1"]')
    row.wait_for()
    assert row.locator(".match-row__score bdi").inner_text().strip() == "02:30"
    assert api.count("/api/scores") == 1

    assert_page_ok(page, logs, api, lang, width)


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_settings_timezone_stepper(open_page, api, lang, width):
    """Boutons − / + (clavier) et « heure de mon appareil » dans les paramètres."""
    page, logs = open_page(api, lang, width, "/index.html#parametres")
    value = page.locator("#settings-tz-value")
    plus = page.locator("#settings-tz-plus")
    minus = page.locator("#settings-tz-minus")
    device = page.locator("#settings-tz-device")
    link = page.locator("a.fixtures-timezone")
    assert value.inner_text() == "GMT"

    plus.focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    assert value.inner_text() == "GMT+2"
    assert link.inner_text() == "GMT+2"

    for _ in range(3):
        minus.click()
    assert value.inner_text() == "GMT\u22121"

    for _ in range(20):
        plus.click(force=True)
    assert value.inner_text() == "GMT+14"
    assert plus.get_attribute("aria-disabled") == "true"

    device.click()
    assert device.get_attribute("aria-checked") == "true"
    minus.click()
    assert device.get_attribute("aria-checked") == "false"

    assert_page_ok(page, logs, api, lang, width)


# ---------------------------------------------------------------------------
# Accueil → fiche match via le score
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_score_click_navigates_to_match_page(open_page, api, lang, width):
    page, logs = open_page(api, lang, width, "/index.html")
    page.wait_for_selector("#fixtures .match-row")

    link = page.locator('#fixtures .match-row[data-match-id="9001"] a.match-link')
    assert link.get_attribute("href") == f"match.html?id=9001&lang={lang}"
    link.click()
    page.wait_for_url(re.compile(r"/match\.html\?id=9001&lang=" + lang + r"$"))
    page.wait_for_selector("#match-card .match-row")
    page.wait_for_selector("#h2h-card .match-row")

    parsed = urlparse(page.url)
    query = parse_qs(parsed.query)
    assert parsed.path.endswith("/match.html")
    assert query.get("id") == ["9001"]
    assert query.get("lang") == [lang]

    match_text = page.locator("#match-card").inner_text()
    for expected in (
        "Arsenal",
        "Chelsea",
        "2 - 1",
        TEXT[lang]["pl.name"],
        "Emirates Stadium",
    ):
        assert expected in match_text, f"{expected!r} absent de #match-card"
    assert page.locator("#match-card .match-row").count() == 1
    assert page.locator("#h2h-card .match-row").count() == 4

    detail_calls = api.requests_for("/api/fixtures/9001")
    h2h_calls = api.requests_for("/api/fixtures/9001/h2h")
    assert len(detail_calls) == 1 and detail_calls[0]["query"].get("lang") == [lang]
    assert len(h2h_calls) == 1 and h2h_calls[0]["query"].get("lang") == [lang]

    assert_page_ok(page, logs, api, lang, width)


# ---------------------------------------------------------------------------
# Accueil → fiche club via un lien d'équipe
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_club_click_navigates_to_team_page(open_page, api, lang, width):
    page, logs = open_page(api, lang, width, "/index.html")
    page.wait_for_selector("#fixtures .match-row")

    team_link = page.locator(
        '#fixtures .match-row[data-match-id="9001"] .team-link'
    ).first
    assert team_link.get_attribute("href") == f"team.html?id=801&lang={lang}"
    team_link.click()
    page.wait_for_url(re.compile(r"/team\.html\?id=801&lang=" + lang + r"$"))
    page.wait_for_selector("#team-card .standings-card__title")

    assert page.locator("#team-card .standings-card__title").inner_text().strip() == "Arsenal"
    team_text = page.locator("#team-card").inner_text()
    for expected in ("England", "Arsenal Stadium", "Coach Example"):
        assert expected in team_text, f"{expected!r} absent de #team-card"

    page.wait_for_selector("#squad-card li")
    assert page.locator("#squad-card li").count() == 3
    page.wait_for_selector("#matches-card .match-row")
    assert page.locator("#matches-card .match-row").count() == 2

    # Derniers résultats : 4 matchs terminés, du plus récent au plus ancien.
    page.wait_for_function(
        "() => document.querySelectorAll('#results-card .match-row').length === 4"
    )
    assert page.locator("#results-card .match-row").count() == 4
    result_hrefs = page.eval_on_selector_all(
        "#results-card .match-row a[href^='match.html?id=']",
        "els => els.map(e => e.getAttribute('href'))",
    )
    assert result_hrefs == [
        f"match.html?id={mid}&lang={lang}" for mid in (8101, 8102, 8103, 8104)
    ]

    assert api.count("/api/teams/801") == 1
    matches_calls = api.requests_for("/api/teams/801/matches")
    assert len(matches_calls) == 1
    assert matches_calls[0]["query"].get("lang") == [lang]
    results_calls = api.requests_for("/api/teams/801/results")
    assert len(results_calls) == 1
    assert results_calls[0]["query"].get("lang") == [lang]

    assert_page_ok(page, logs, api, lang, width)


# ---------------------------------------------------------------------------
# Fiche club : anti-spoiler sur les derniers résultats (bouton unique)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_team_results_spoiler_hides_and_reveals_scores(open_page, api, lang, width):
    page, logs = open_page(api, lang, width, "/index.html")
    page.wait_for_selector("#fixtures .match-row")
    t = TEXT[lang]

    # Active l'anti-spoiler depuis les réglages (même séquence que le test
    # test_spoiler_switch_hides_and_reveals_scores).
    open_settings(page)
    page.click("#settings-spoiler")
    page.wait_for_function(
        "() => document.getElementById('settings-spoiler').getAttribute('aria-checked') === 'true'"
    )
    page.keyboard.press("Escape")
    wait_settings_closed(page)

    # Navigation vers la fiche du club 801 depuis un lien d'équipe.
    page.locator('#fixtures .match-row[data-match-id="9001"] .team-link').first.click()
    page.wait_for_url(re.compile(r"/team\.html\?id=801&lang=" + lang + r"$"))
    page.wait_for_selector("#team-card .standings-card__title")
    page.wait_for_function(
        "() => document.querySelectorAll('#results-card .match-row').length === 4"
    )

    # Bouton unique de révélation : présent, visible, avant les lignes.
    toggle = page.locator('#results-card [data-action="toggle-spoiler"]')
    assert toggle.count() == 1
    assert toggle.is_visible()
    order = page.evaluate(
        """() => {
            const btn = document.querySelector('#results-card [data-action="toggle-spoiler"]');
            const row = document.querySelector('#results-card .match-row');
            const br = btn.getBoundingClientRect();
            const rr = row.getBoundingClientRect();
            const pos = btn.compareDocumentPosition(row);
            return {
                domBefore: !!(pos & Node.DOCUMENT_POSITION_FOLLOWING),
                topBefore: br.top <= rr.top,
            };
        }"""
    )
    assert order["domBefore"], "Le bouton anti-spoiler doit précéder les résultats dans le DOM"
    assert order["topBefore"], f"Le bouton anti-spoiler doit être au-dessus des résultats : {order}"

    hidden = t["spoiler.hiddenScore"]
    scores = ("3 - 1", "0 - 2", "1 - 0", "2 - 2")

    score_texts = page.eval_on_selector_all(
        "#results-card .match-row .match-row__score",
        "els => els.map(e => e.textContent)",
    )
    assert len(score_texts) == 4
    for text in score_texts:
        assert hidden in text, f"{hidden!r} absent de {text!r}"
        for score in scores:
            assert score not in text, f"Score {score!r} visible malgré le spoiler : {text!r}"

    # Aucun score simulé n'apparaît dans le DOM de #results-card (texte ni
    # attributs, y compris aria-label éventuels).
    card_dump = page.evaluate(
        """() => {
            const card = document.getElementById('results-card');
            const parts = [card.textContent || ''];
            card.querySelectorAll('*').forEach((node) => {
                for (const attr of node.attributes) {
                    parts.push(attr.value);
                }
            });
            return parts.join('\\n');
        }"""
    )
    for score in scores:
        assert score not in card_dump, f"Score {score!r} présent dans #results-card masqué"

    # Révélation au clavier (focus + Entrée) : les 4 scores apparaissent,
    # sans nouvel appel réseau.
    results_calls_before = api.count("/api/teams/801/results")
    assert results_calls_before == 1
    toggle.focus()
    page.keyboard.press("Enter")
    page.wait_for_function(
        """(scores) => {
            const text = document.getElementById('results-card').textContent || '';
            return scores.every((score) => text.includes(score));
        }""",
        arg=list(scores),
    )
    revealed_texts = page.eval_on_selector_all(
        "#results-card .match-row .match-row__score",
        "els => els.map(e => e.textContent)",
    )
    assert len(revealed_texts) == 4
    for score, text in zip(scores, revealed_texts):
        assert score in text, f"Score {score!r} absent après révélation : {text!r}"
    assert page.locator('#results-card [data-action="toggle-spoiler"]').count() == 1
    assert api.count("/api/teams/801/results") == results_calls_before

    assert_page_ok(page, logs, api, lang, width)


# ---------------------------------------------------------------------------
# Fiche club : échec /results (502) — club et prochains matchs conservés
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_team_results_502_keeps_club_and_matches(open_page, api, lang, width):
    api.results_status = 502
    page, logs = open_page(
        api, lang, width, f"/team.html?id=801&lang={lang}"
    )
    page.wait_for_selector("#team-card .standings-card__title")
    t = TEXT[lang]

    assert page.locator("#team-card .standings-card__title").inner_text().strip() == "Arsenal"
    team_text = page.locator("#team-card").inner_text()
    for expected in ("England", "Arsenal Stadium", "Coach Example"):
        assert expected in team_text, f"{expected!r} absent de #team-card"

    page.wait_for_selector("#matches-card .match-row")
    assert page.locator("#matches-card .match-row").count() == 2
    assert page.evaluate(
        "() => document.getElementById('matches-section').hidden === false"
        " && document.getElementById('matches-card').hidden === false"
    )

    page.wait_for_selector('#results-card [data-action="retry-results"]', state="visible")
    results_text = page.locator("#results-card").inner_text()
    assert t["results.error"] in results_text
    assert t["match.api.server"] in results_text
    retry = page.locator('#results-card [data-action="retry-results"]')
    assert retry.inner_text().strip() == t["team.retry"]
    assert page.locator("#results-card .match-row").count() == 0
    assert page.evaluate("() => document.getElementById('results-section').hidden === false")

    results_calls = api.requests_for("/api/teams/801/results")
    assert len(results_calls) == 1
    assert results_calls[0]["query"].get("lang") == [lang]

    # « Failed to load resource: ... 502 » : journalisation navigateur
    # inévitable de la panne injectée, pas une erreur de l'application.
    assert_page_ok(page, logs, api, lang, width, allow_resource_errors=True)


# ---------------------------------------------------------------------------
# Anti-spoiler : scores masqués puis révélation match par match
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_spoiler_switch_hides_and_reveals_scores(open_page, api, lang, width):
    page, logs = open_page(api, lang, width, "/index.html")
    page.wait_for_selector("#fixtures .match-row")
    t = TEXT[lang]

    row_9001 = page.locator('#fixtures .match-row[data-match-id="9001"]')
    row_9002 = page.locator('#fixtures .match-row[data-match-id="9002"]')
    assert "2 - 1" in row_9001.locator(".match-row__score").inner_text()

    open_settings(page)
    page.click("#settings-spoiler")
    page.wait_for_function(
        "() => document.getElementById('settings-spoiler').getAttribute('aria-checked') === 'true'"
    )
    stored = json.loads(page.evaluate("() => localStorage.getItem('pitchside.settings')"))
    assert stored.get("spoiler") is True
    preview = page.locator("#settings-preview-score").inner_text().strip()
    assert preview == t["spoiler.hiddenScore"]
    assert "2" not in preview

    # Fermeture par Échap (le popstate referme la vue).
    page.keyboard.press("Escape")
    wait_settings_closed(page)

    page.wait_for_function(
        """(txt) => {
            const score = document.querySelector('#fixtures .match-row[data-match-id="9001"] .match-row__score');
            return score && score.textContent.includes(txt);
        }""",
        arg=t["spoiler.hiddenScore"],
    )
    score_text = row_9001.locator(".match-row__score").inner_text()
    assert t["spoiler.hiddenScore"] in score_text
    assert "2 - 1" not in score_text
    assert "3 - 1" not in row_9002.locator(".match-row__score").inner_text()

    # Bandeau également masqué.
    page.wait_for_function(
        """(txt) => {
            const el = document.querySelector('#scores-ribbon-list .score-pill:not(.score-pill--clone) .score-pill__score');
            return el && el.textContent.includes(txt);
        }""",
        arg=t["spoiler.hiddenScore"],
    )

    # Révélation au CLAVIER (focus + Entrée) : vérifie la logique de
    # révélation match par match. La cliquabilité à la souris du bouton est
    # documentée séparément (test_bug_spoiler_reveal_button_mouse_unclickable)
    # : le bouton déborde de sa cellule et le nom du club extérieur le recouvre.
    reveal = row_9001.locator('[data-action="spoiler-reveal"]')
    label = reveal.get_attribute("aria-label")
    assert label.startswith(t["spoiler.reveal"])
    assert "Arsenal" in label and "Chelsea" in label
    reveal.focus()
    page.keyboard.press("Enter")
    page.wait_for_function(
        """() => {
            const score = document.querySelector('#fixtures .match-row[data-match-id="9001"] .match-row__score');
            return score && score.textContent.includes('2 - 1');
        }"""
    )
    assert "2 - 1" in row_9001.locator(".match-row__score").inner_text()
    # Révélation limitée au match révélé : l'autre match reste masqué.
    assert "3 - 1" not in row_9002.locator(".match-row__score").inner_text()
    assert t["spoiler.hiddenScore"] in row_9002.locator(".match-row__score").inner_text()
    # Match terminé : le bouton reste et remasque le score.
    toggle = row_9001.locator('[data-action="spoiler-reveal"]')
    assert toggle.count() == 1
    toggle.focus()
    page.keyboard.press("Enter")
    page.wait_for_function(
        """() => !document.querySelector('#fixtures .match-row[data-match-id="9001"] .match-row__score').textContent.includes('2 - 1')"""
    )
    # On révèle à nouveau pour que la suite du test parte du même état.
    toggle.focus()
    page.keyboard.press("Enter")
    page.wait_for_function(
        """() => document.querySelector('#fixtures .match-row[data-match-id="9001"] .match-row__score').textContent.includes('2 - 1')"""
    )

    # Bascule bidirectionnelle sur un match EN DIRECT (9003) : la ligne live
    # conserve son bouton (libellés spoiler.reveal / spoiler.hide) —
    # révélation puis re-masquage au clavier.
    row_9003 = page.locator('#fixtures .match-row[data-match-id="9003"]')
    assert t["spoiler.hiddenScore"] in row_9003.locator(".match-row__score").inner_text()
    reveal3 = row_9003.locator('[data-action="spoiler-reveal"]')
    assert reveal3.get_attribute("aria-label").startswith(t["spoiler.reveal"])
    reveal3.focus()
    page.keyboard.press("Enter")
    page.wait_for_function(
        """() => {
            const score = document.querySelector('#fixtures .match-row[data-match-id="9003"] .match-row__score');
            return score && score.textContent.includes('0 - 0');
        }"""
    )
    assert "0 - 0" in row_9003.locator(".match-row__score").inner_text()
    hide3 = row_9003.locator('[data-action="spoiler-reveal"]')
    assert hide3.get_attribute("aria-label").startswith(t["spoiler.hide"])
    hide3.focus()
    page.keyboard.press("Enter")
    page.wait_for_function(
        """(txt) => {
            const score = document.querySelector('#fixtures .match-row[data-match-id="9003"] .match-row__score');
            return score && score.textContent.includes(txt);
        }""",
        arg=t["spoiler.hiddenScore"],
    )
    assert "0 - 0" not in row_9003.locator(".match-row__score").inner_text()

    assert_page_ok(page, logs, api, lang, width)


# ---------------------------------------------------------------------------
# BUG documenté : bouton de révélation anti-spoiler non cliquable à la souris
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_bug_spoiler_reveal_button_mouse_unclickable(open_page, api, lang, width):
    """BUG css/style.css + js/app.js — révélation anti-spoiler impossible
    à la souris.

    Avec le réglage « Masquer les scores » actif, js/app.js
    (spoilerButtonMarkup / spoilerHiddenScoreMarkup, ~l.2279-2288) place dans
    la cellule centrale .match-row__score le texte masqué (~72-93 px) SUIVI du
    bouton 👁, avec un simple « style inline minimal ». Or css/style.css fixe
    cette colonne à 60 px (≤760 px, ~l.2226) / 72 px (l.2223) avec
    white-space:nowrap et overflow:visible (~l.897-909) : le contenu déborde
    (~21-26 px à droite) et le bouton se retrouve SOUS le nom de l'équipe
    extérieur — la cellule .match-row__team--away, peinte après dans le DOM,
    intercepte le pointeur. Tout clic souris sur 👁 atterrit sur le lien du
    club adverse (navigation vers team.html) au lieu de révéler le score.

    Mesures (probe e2e, match 9001 Arsenal–Chelsea, FR) :
      320 px  : cellule score [130..190] (scrollWidth 86), bouton [202.1..216.1],
                « Chelsea » [197..225.3] recouvre entièrement le bouton.
      1280 px : cellule score [604..676] (scrollWidth 93), bouton [683.1..697.1],
                « Chelsea » [689..744.7] recouvre le bouton.
    Constaté en FR et AR, à 320 px et 1280 px. La révélation au clavier
    (focus + Entrée) fonctionne : le défaut ne concerne que la souris.

    Ce test échoue tant que le code applicatif n'est pas corrigé
    (ex. : colonne centrale adaptative, bouton en position:sticky/absolu
    dans la cellule, ou libellé masqué + icône seule).
    """
    page, logs = open_page(api, lang, width, "/index.html")
    page.wait_for_selector("#fixtures .match-row")
    t = TEXT[lang]

    open_settings(page)
    page.click("#settings-spoiler")
    page.wait_for_function(
        "() => document.getElementById('settings-spoiler').getAttribute('aria-checked') === 'true'"
    )
    page.keyboard.press("Escape")
    wait_settings_closed(page)
    page.wait_for_function(
        """(txt) => {
            const score = document.querySelector('#fixtures .match-row[data-match-id="9001"] .match-row__score');
            return score && score.textContent.includes(txt);
        }""",
        arg=t["spoiler.hiddenScore"],
    )

    row = page.locator('#fixtures .match-row[data-match-id="9001"]')
    btn = row.locator('[data-action="spoiler-reveal"]')
    try:
        btn.click(timeout=2500)
    except Exception:
        pass  # clic intercepté : le diagnostic ci-dessous documente le bug.

    score_text = row.locator(".match-row__score").inner_text()
    if "2 - 1" in score_text:
        return  # Bug corrigé : le clic à la souris révèle bien le score.

    evidence = page.evaluate(
        """() => {
            const row = document.querySelector('#fixtures .match-row[data-match-id="9001"]');
            const btn = row.querySelector('[data-action="spoiler-reveal"]');
            btn.scrollIntoView({block: "center"});
            const b = btn.getBoundingClientRect();
            const cell = row.querySelector('.match-row__score');
            const sc = cell.getBoundingClientRect();
            const away = row.querySelector('.match-row__team--away .match-row__team-name');
            const an = away ? away.getBoundingClientRect() : null;
            const cx = b.left + b.width / 2, cy = b.top + b.height / 2;
            const topEl = document.elementFromPoint(cx, cy);
            return {
                btn: {left: +b.left.toFixed(1), right: +b.right.toFixed(1)},
                scoreCell: {left: +sc.left.toFixed(1), right: +sc.right.toFixed(1),
                            scrollWidth: cell.scrollWidth, clientWidth: cell.clientWidth},
                awayName: an ? {left: +an.left.toFixed(1), right: +an.right.toFixed(1)} : null,
                topAtBtnCenter: topEl ? (topEl.tagName + "." + topEl.className) : null,
                btnFullyOutsideCell: b.left >= sc.right || b.right <= sc.left,
            };
        }"""
    )
    assert False, (
        "BUG css/style.css (.match-row__score : colonne centrale fixe 60/72 px, "
        "white-space:nowrap, overflow:visible) + js/app.js (spoilerButtonMarkup : "
        "texte masqué + bouton 👁 dans cette cellule) : le bouton de révélation "
        "déborde de sa cellule et le nom du club extérieur le recouvre — le clic "
        f"souris ne révèle pas le score. Géométrie : {json.dumps(evidence)}"
    )


# ---------------------------------------------------------------------------
# Réglages : interrupteur du bandeau (ticker on/off)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_ticker_switch_off_and_on(open_page, api, lang, width):
    page, logs = open_page(api, lang, width, "/index.html")
    page.wait_for_selector("#fixtures .match-row")
    wait_ribbon_visible(page)

    open_settings(page)
    page.wait_for_function(
        "() => document.getElementById('settings-ticker').getAttribute('aria-checked') === 'true'"
    )
    page.click("#settings-ticker")
    page.wait_for_function(
        "() => document.getElementById('settings-ticker').getAttribute('aria-checked') === 'false'"
    )
    stored = json.loads(page.evaluate("() => localStorage.getItem('pitchside.settings')"))
    assert stored.get("ticker") is False
    assert page.get_attribute("#settings-ticker-demo", "data-ticker") == "off"
    assert page.evaluate(
        "() => document.getElementById('settings-speed-fieldset').disabled === true"
    )
    # Le bandeau (hors vue masquée par CSS) est bien passé à hidden.
    page.wait_for_function(
        "() => document.getElementById('scores-ribbon').hidden === true"
        " && document.getElementById('ticker-toggle').hidden === true"
    )

    # Fermeture par le bouton Retour de la vue Paramètres.
    page.click("#settings-back")
    wait_settings_closed(page)
    assert page.evaluate("() => document.getElementById('scores-ribbon').hidden") is True

    # Réactivation de l'interrupteur → bandeau de nouveau visible.
    open_settings(page)
    page.click("#settings-ticker")
    page.wait_for_function(
        "() => document.getElementById('settings-ticker').getAttribute('aria-checked') === 'true'"
    )
    stored = json.loads(page.evaluate("() => localStorage.getItem('pitchside.settings')"))
    assert stored.get("ticker") is True
    assert page.get_attribute("#settings-ticker-demo", "data-ticker") == "on"
    assert page.evaluate(
        "() => document.getElementById('settings-speed-fieldset').disabled === false"
    )
    page.keyboard.press("Escape")
    wait_settings_closed(page)

    wait_ribbon_visible(page)
    page.wait_for_selector("#ticker-toggle:not([hidden])")
    page.wait_for_function(
        "(n) => document.querySelectorAll('#scores-ribbon-list .score-pill:not(.score-pill--clone)').length === n",
        arg=len(api.ds.all_today_ids),
    )

    assert_page_ok(page, logs, api, lang, width)


# ---------------------------------------------------------------------------
# Réinitialisation avec confirmation + persistance
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_settings_reset_with_confirmation_and_persistence(open_page, api, lang, width):
    page, logs = open_page(api, lang, width, "/index.html")
    page.wait_for_selector("#fixtures .match-row")
    t = TEXT[lang]

    open_settings(page)
    page.click("#settings-spoiler")
    page.wait_for_function(
        "() => document.getElementById('settings-spoiler').getAttribute('aria-checked') === 'true'"
    )
    page.click("#settings-ticker")
    page.wait_for_function(
        "() => document.getElementById('settings-ticker').getAttribute('aria-checked') === 'false'"
    )
    stored = json.loads(page.evaluate("() => localStorage.getItem('pitchside.settings')"))
    assert stored.get("spoiler") is True and stored.get("ticker") is False

    # Confirmation annulée : rien ne change.
    page.click("#settings-reset")
    page.wait_for_selector("#settings-reset-confirm:not([hidden])")
    assert page.evaluate("() => document.activeElement.id") == "settings-reset-confirm-yes"
    page.click("#settings-reset-cancel")
    page.wait_for_function("() => document.getElementById('settings-reset-confirm').hidden === true")
    assert page.evaluate("() => document.activeElement.id") == "settings-reset"
    stored = json.loads(page.evaluate("() => localStorage.getItem('pitchside.settings')"))
    assert stored.get("spoiler") is True and stored.get("ticker") is False
    assert page.get_attribute("#settings-spoiler", "aria-checked") == "true"
    assert page.get_attribute("#settings-ticker", "aria-checked") == "false"

    # Confirmation acceptée : valeurs par défaut restaurées.
    page.click("#settings-reset")
    page.wait_for_selector("#settings-reset-confirm:not([hidden])")
    page.click("#settings-reset-confirm-yes")
    page.wait_for_function(
        "() => document.getElementById('settings-reset-confirm').hidden === true"
        " && document.getElementById('settings-spoiler').getAttribute('aria-checked') === 'false'"
        " && document.getElementById('settings-ticker').getAttribute('aria-checked') === 'true'"
    )
    assert page.evaluate("() => document.activeElement.id") == "settings-reset"
    assert t["settings.resetDone"] in page.locator("#settings-status").inner_text()
    assert "2" in page.locator("#settings-preview-score").inner_text()

    # resetSettings supprime la clé (ou, selon implémentation, y écrit les
    # défauts) : on accepte les deux, mais les valeurs doivent être les défauts.
    raw = page.evaluate("() => localStorage.getItem('pitchside.settings')")
    if raw is not None:
        stored = json.loads(raw)
        for key, expected in DEFAULTS.items():
            assert stored.get(key) == expected, f"{key}: {stored.get(key)!r} != {expected!r}"
    assert page.evaluate(
        "() => document.getElementById('scores-ribbon').hidden === false"
    )

    # Persistance après rechargement : les défauts restent appliqués.
    page.keyboard.press("Escape")
    wait_settings_closed(page)
    page.reload(wait_until="load")
    page.wait_for_selector("#fixtures .match-row")
    wait_ribbon_visible(page)

    assert "2 - 1" in page.locator(
        '#fixtures .match-row[data-match-id="9001"] .match-row__score'
    ).inner_text()
    settings = page.evaluate("() => window.Pitchside.getSettings()")
    for key, expected in DEFAULTS.items():
        assert settings.get(key) == expected, f"Après reload, {key}: {settings.get(key)!r}"

    assert_page_ok(page, logs, api, lang, width)


# ---------------------------------------------------------------------------
# Pause / reprise du défilement (#ticker-toggle)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_ticker_pause_button(open_page, api, lang, width):
    page, logs = open_page(api, lang, width, "/index.html")
    page.wait_for_selector("#fixtures .match-row")
    wait_ribbon_visible(page)
    page.wait_for_selector("#ticker-toggle:not([hidden])")
    t = TEXT[lang]

    toggle = page.locator("#ticker-toggle")
    assert page.evaluate(
        "() => sessionStorage.getItem('pitchside:tickerPaused')"
    ) in (None, "0")
    assert toggle.get_attribute("aria-pressed") == "false"
    assert toggle.get_attribute("aria-label") == t["ticker.pause"]

    toggle.click()
    page.wait_for_function(
        "() => document.getElementById('ticker-toggle').getAttribute('aria-pressed') === 'true'"
    )
    assert toggle.get_attribute("aria-label") == t["ticker.resume"]
    assert page.evaluate(
        "() => sessionStorage.getItem('pitchside:tickerPaused')"
    ) == "1"

    # La pause persiste après rechargement (sessionStorage).
    page.reload(wait_until="load")
    page.wait_for_selector("#fixtures .match-row")
    wait_ribbon_visible(page)
    page.wait_for_selector("#ticker-toggle:not([hidden])")
    assert page.get_attribute("#ticker-toggle", "aria-pressed") == "true"
    assert page.get_attribute("#ticker-toggle", "aria-label") == t["ticker.resume"]
    assert page.evaluate(
        "() => sessionStorage.getItem('pitchside:tickerPaused')"
    ) == "1"

    # Reprise.
    page.click("#ticker-toggle")
    page.wait_for_function(
        "() => document.getElementById('ticker-toggle').getAttribute('aria-pressed') === 'false'"
    )
    assert page.get_attribute("#ticker-toggle", "aria-label") == t["ticker.pause"]
    assert page.evaluate(
        "() => sessionStorage.getItem('pitchside:tickerPaused')"
    ) == "0"

    assert_page_ok(page, logs, api, lang, width)


# ---------------------------------------------------------------------------
# Fiche match : confrontations (données, filtrage, tri, plus gros résultat)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_match_page_h2h_data(open_page, api, lang, width):
    page, logs = open_page(
        api, lang, width, f"/match.html?id=9001&lang={lang}"
    )
    page.wait_for_selector("#match-card .match-row")
    page.wait_for_function(
        "() => document.querySelectorAll('#h2h-card .match-row').length === 4"
    )
    t = TEXT[lang]

    match_text = page.locator("#match-card").inner_text()
    for expected in (
        "Arsenal",
        "Chelsea",
        "2 - 1",
        TEXT[lang]["pl.name"],
        "Emirates Stadium",
    ):
        assert expected in match_text, f"{expected!r} absent de #match-card"

    # Seuls les matchs FINISHED, dédupliqués, sans le match courant, triés
    # du plus récent au plus ancien ; aucune ligne club imbriquée.
    hrefs = page.eval_on_selector_all(
        "#h2h-card a.match-row", "els => els.map(e => e.getAttribute('href'))"
    )
    expected_ids = [8002, 8001, 8003, 8004]
    assert len(hrefs) == 4
    for href, expected_id in zip(hrefs, expected_ids):
        assert href == f"match.html?id={expected_id}&lang={lang}"
    assert page.locator("#h2h-card .team-link").count() == 0
    assert page.locator("#h2h-card .match-row").count() == 4
    h2h_text = page.locator("#h2h-card").inner_text()
    assert "1 - 1" in h2h_text and "3 - 0" in h2h_text

    # Plus gros résultat (écart 3 pour 8001).
    page.wait_for_selector("#best-card:not([hidden])")
    best_text = page.locator("#best-card").inner_text()
    assert t["best.title"] in best_text
    assert "3 - 0" in best_text

    assert api.requests_for("/api/fixtures/9001")[0]["query"].get("lang") == [lang]
    assert api.requests_for("/api/fixtures/9001/h2h")[0]["query"].get("lang") == [lang]

    assert_page_ok(page, logs, api, lang, width)


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_match_page_h2h_empty(open_page, api, lang, width):
    api.h2h_empty = True
    page, logs = open_page(
        api, lang, width, f"/match.html?id=9001&lang={lang}"
    )
    page.wait_for_selector("#match-card .match-row")
    t = TEXT[lang]
    page.wait_for_function(
        "(txt) => document.getElementById('h2h-card').textContent.includes(txt)",
        arg=t["h2h.empty"],
    )
    assert page.locator("#h2h-card .match-row").count() == 0
    assert page.evaluate(
        "() => document.getElementById('best-card').hidden === true"
        " && document.getElementById('h2h-section').hidden === false"
    )
    assert_page_ok(page, logs, api, lang, width)


# ---------------------------------------------------------------------------
# Fiche match : HTTP 503 puis réessai (fixture puis h2h)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_match_fixture_503_translated_error_and_retry(open_page, api, lang, width):
    api.fixture_fail_once = 503
    page, logs = open_page(
        api, lang, width, f"/match.html?id=9001&lang={lang}"
    )
    page.wait_for_selector('#match-card [data-action="retry"]')
    t = TEXT[lang]

    card_text = page.locator("#match-card").inner_text()
    assert t["match.unavailable"] in card_text
    assert t["match.api.server"] in card_text
    retry = page.locator('#match-card [data-action="retry"]')
    assert retry.inner_text().strip() == t["match.retry"]
    assert page.locator("#match-card .match-row").count() == 0
    assert page.evaluate("() => document.getElementById('h2h-section').hidden === true")

    # Réessai : la fixture puis les confrontations se chargent.
    retry.click()
    page.wait_for_selector("#match-card .match-row")
    page.wait_for_function(
        "() => document.querySelectorAll('#h2h-card .match-row').length === 4"
    )
    card_text = page.locator("#match-card").inner_text()
    assert "Arsenal" in card_text and "2 - 1" in card_text
    assert api.count("/api/fixtures/9001") == 2
    assert api.count("/api/fixtures/9001/h2h") == 2

    # « Failed to load resource: ... 503 » : journalisation navigateur
    # inévitable de la panne injectée, pas une erreur de l'application.
    assert_page_ok(page, logs, api, lang, width, allow_resource_errors=True)


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_match_h2h_503_keeps_fixture_and_retries(open_page, api, lang, width):
    api.h2h_fail_once = 503
    page, logs = open_page(
        api, lang, width, f"/match.html?id=9001&lang={lang}"
    )
    page.wait_for_selector("#match-card .match-row")
    page.wait_for_selector('#h2h-card [data-action="retry-h2h"]', state="visible")
    t = TEXT[lang]

    # La fixture reste affichée malgré l'échec h2h.
    assert "Arsenal" in page.locator("#match-card").inner_text()
    h2h_text = page.locator("#h2h-card").inner_text()
    assert t["h2h.error"] in h2h_text
    assert t["match.api.server"] in h2h_text
    retry = page.locator('#h2h-card [data-action="retry-h2h"]')
    assert retry.inner_text().strip() == t["h2h.retry"]
    assert page.locator("#h2h-card .match-row").count() == 0
    assert page.evaluate("() => document.getElementById('best-card').hidden === true")

    # Le réessai h2h ne recharge QUE le h2h (la fixture n'est pas refetchée).
    retry.click()
    page.wait_for_function(
        "() => document.querySelectorAll('#h2h-card .match-row').length === 4"
    )
    page.wait_for_selector("#best-card:not([hidden])")
    assert t["h2h.error"] not in page.locator("#h2h-card").inner_text()
    assert api.count("/api/fixtures/9001") == 1
    assert api.count("/api/fixtures/9001/h2h") == 2

    # « Failed to load resource: ... 503 » : journalisation navigateur
    # inévitable de la panne injectée, pas une erreur de l'application.
    assert_page_ok(page, logs, api, lang, width, allow_resource_errors=True)


# ---------------------------------------------------------------------------
# Accueil : échec API scores (503) puis réessai ; quota (429)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_home_scores_503_translated_error_and_retry(open_page, api, dataset, lang, width):
    api.scores_fail_once = 503
    page, logs = open_page(api, lang, width, "/index.html")
    page.wait_for_selector('#fixtures [data-action="retry-fixtures"]')
    t = TEXT[lang]

    fixtures_text = page.locator("#fixtures").inner_text()
    assert t["fixtures.error"] in fixtures_text
    assert t["home.api.server"] in fixtures_text
    retry = page.locator('#fixtures [data-action="retry-fixtures"]')
    assert retry.inner_text().strip() == t["fixtures.retry"]
    assert page.locator("#fixtures .match-row").count() == 0
    assert page.evaluate("() => document.getElementById('scores-ribbon').hidden === true")

    retry.click()
    page.wait_for_selector("#fixtures .match-row")
    wait_fixture_ids(page, dataset.all_today_ids)
    wait_ribbon_visible(page)
    assert api.count("/api/scores") == 2
    assert page.locator('#fixtures [data-action="retry-fixtures"]').count() == 0

    # « Failed to load resource: ... 503 » : journalisation navigateur
    # inévitable de la panne injectée, pas une erreur de l'application.
    assert_page_ok(page, logs, api, lang, width, allow_resource_errors=True)


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_home_scores_quota_429_behavior(open_page, api, lang, width):
    """Quota atteint (HTTP 429) : comportement actuel de l'application.

    Observations (signalées dans le rapport, pas des corrections) :
    - statusKind(429) vaut « client » (js/app.js ~l.745) : l'utilisateur voit
      le message générique « Requête refusée par le serveur. » (api.client).
      Il n'existe aucune clé i18n dédiée au quota / rate limit pour
      /api/scores, et l'en-tête Retry-After n'est pas exploité côté client.
    - Changer de jour en état d'erreur n'est PAS inerte : handleDaySelect
      (js/app.js ~l.4222-4232) rappelle requestRefresh("fixtures") « par
      sécurité » tant que les données ne sont pas chargées. Le quota est donc
      interrogé à nouveau à chaque changement de jour pendant une panne ;
      l'UI d'erreur est temporairement remplacée par le chargement, puis le
      second échec 429 restaure le message et le bouton Réessayer.

    Le test décrit ce comportement réel : pas de crash, message traduit,
    bouton Réessayer restauré après le second échec.
    """
    api.scores_status = 429
    page, logs = open_page(api, lang, width, "/index.html")
    page.wait_for_selector('#fixtures [data-action="retry-fixtures"]')
    t = TEXT[lang]

    fixtures_text = page.locator("#fixtures").inner_text()
    assert t["fixtures.error"] in fixtures_text
    assert t["home.api.client"] in fixtures_text
    assert t["home.api.server"] not in fixtures_text
    assert page.locator('#fixtures [data-action="retry-fixtures"]').count() == 1
    assert page.locator("#fixtures .match-row").count() == 0
    assert page.evaluate("() => document.getElementById('scores-ribbon').hidden === true")

    # Changer de jour en état d'erreur : aria-pressed bascule, puis une
    # requête de sécurité est émise (données non chargées). Le mock sert un
    # second 429 ; l'UI d'erreur doit être restaurée.
    page.click('[data-action="day"][data-day="-1"]')
    assert page.get_attribute('[data-action="day"][data-day="-1"]', "aria-pressed") == "true"
    # Marge généreuse : sous charge CI, l'émission puis l'échec du second
    # 429 peuvent mettre plusieurs secondes.
    deadline = time.monotonic() + 15.0
    while api.count("/api/scores") < 2 and time.monotonic() < deadline:
        page.wait_for_timeout(50)
    assert api.count("/api/scores") == 2, (
        "handleDaySelect doit relancer une requête quand les fixtures ne sont "
        "pas chargées (js/app.js ~l.4229-4231)"
    )
    page.wait_for_function(
        "() => document.querySelectorAll('#fixtures [data-action=\"retry-fixtures\"]').length === 1",
        timeout=15000,
    )
    fixtures_text = page.locator("#fixtures").inner_text()
    assert t["fixtures.error"] in fixtures_text
    assert t["home.api.client"] in fixtures_text
    assert page.locator("#fixtures .match-row").count() == 0

    # Le navigateur journalise chaque réponse HTTP en échec (« Failed to load
    # resource: ... 429 ») : artifact inévitable de l'injection de panne, pas
    # une erreur de l'application.
    assert_page_ok(page, logs, api, lang, width, allow_resource_errors=True)


# ---------------------------------------------------------------------------
# Clavier : Tab atteint les éléments clés, focus visible, Échap, pas de piège
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_keyboard_tabs_visible_focus_escape_and_no_focus_trap(
    open_page, api, lang, width
):
    page, logs = open_page(api, lang, width, "/index.html")
    page.wait_for_selector("#fixtures .match-row")
    wait_ribbon_visible(page)
    page.wait_for_selector("#ticker-toggle:not([hidden])")

    required = {
        "settings": "#btn-settings",
        "ticker_toggle": "#ticker-toggle",
        "day_today": '[data-action="day"][data-day="0"]',
        "comp_filter": "#comp-filter",
        "refresh_toggle": "#refresh-toggle",
        "match_link": "#fixtures .match-link",
        "team_link": "#fixtures .team-link",
    }
    reached = {}
    for _ in range(180):
        page.keyboard.press("Tab")
        info = page.evaluate(
            """(required) => {
                const el = document.activeElement;
                if (!el || el === document.body) return null;
                const style = getComputedStyle(el);
                const focusVisible = el.matches(':focus-visible');
                const outlineVisible = style.outlineStyle !== 'none'
                    && parseFloat(style.outlineWidth) > 0;
                const matched = [];
                for (const [name, sel] of Object.entries(required)) {
                    if (el.matches(sel)) matched.push(name);
                }
                return {matched, focusVisible, outlineVisible, tag: el.tagName, id: el.id || null};
            }""",
            arg=required,
        )
        if not info:
            continue
        for name in info["matched"]:
            if name not in reached:
                reached[name] = info
        if len(reached) == len(required):
            break

    missing = sorted(set(required) - set(reached))
    assert not missing, f"Éléments clés non atteints par Tab : {missing} (atteints={sorted(reached)})"
    for name, info in reached.items():
        assert info["focusVisible"], f":focus-visible absent sur {name} : {info}"
        assert info["outlineVisible"], f"Indicateur de focus invisible sur {name} : {info}"

    # Échap ferme la vue Paramètres et restaure le focus sur l'engrenage.
    open_settings(page)
    page.wait_for_function(
        "() => document.activeElement && document.activeElement.id === 'settings-title'"
    )
    page.keyboard.press("Escape")
    wait_settings_closed(page)
    page.wait_for_function(
        "() => document.activeElement && document.activeElement.id === 'btn-settings'"
    )

    # Pas de piège de focus : #settings-back est le PREMIER élément focusable
    # de la vue (#settings-title le suit dans le DOM). Shift+Tab depuis le
    # titre remonte donc naturellement au bouton Retour ; Shift+Tab depuis
    # « Retour » doit sortir de #parametres vers le contenu principal — le
    # focus n'est jamais bouclé à l'intérieur de la vue (settings.js n'
    # implémente aucun piège : onKeydown ne gère qu'Échap).
    open_settings(page)
    page.wait_for_function(
        "() => document.activeElement && document.activeElement.id === 'settings-title'"
    )
    page.keyboard.press("Shift+Tab")
    natural = page.evaluate("() => document.activeElement && document.activeElement.id")
    assert natural == "settings-back", (
        "Ordre DOM attendu : Shift+Tab depuis le titre atteint #settings-back, "
        f"mais le focus est sur : {natural!r}"
    )
    page.keyboard.press("Shift+Tab")
    outside = page.evaluate(
        """() => {
            const el = document.activeElement;
            const view = document.getElementById('parametres');
            return {
                inside: !!(el && view && view.contains(el)),
                tag: el ? el.tagName : null,
                id: el ? (el.id || null) : null,
            };
        }"""
    )
    assert outside["inside"] is False, f"Le focus reste piégé dans #parametres : {outside}"
    page.keyboard.press("Escape")
    wait_settings_closed(page)

    assert_page_ok(page, logs, api, lang, width)


# ---------------------------------------------------------------------------
# Ordre visuel RTL/LTR : équipes domicile/extérieur et chiffres du score
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("lang", LANGS)
def test_home_and_score_visual_order(open_page, api, lang, width):
    page, logs = open_page(api, lang, width, "/index.html")
    page.wait_for_selector("#fixtures .match-row")
    wait_ribbon_visible(page)

    data = page.evaluate(
        """() => {
            function charX(root, index) {
                if (index < 0) return null;
                const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
                let node;
                let offset = index;
                while ((node = walker.nextNode())) {
                    const len = node.textContent.length;
                    if (offset < len) {
                        const range = document.createRange();
                        range.setStart(node, offset);
                        range.setEnd(node, offset + 1);
                        const rect = range.getBoundingClientRect();
                        return rect.width > 0 ? (rect.left + rect.right) / 2 : null;
                    }
                    offset -= len;
                }
                return null;
            }
            const row = document.querySelector('#fixtures .match-row[data-match-id="9001"]');
            const home = row.querySelector('.match-row__team--home').getBoundingClientRect();
            const away = row.querySelector('.match-row__team--away').getBoundingClientRect();
            const scoreEl = row.querySelector('.match-row__score');
            const scoreText = scoreEl.textContent || '';
            const pill = document.querySelector('#scores-ribbon-list .score-pill:not(.score-pill--clone)');
            const pillScore = pill ? pill.querySelector('.score-pill__score') : null;
            const pillText = pillScore ? (pillScore.textContent || '') : '';
            return {
                homeTeamX: (home.left + home.right) / 2,
                awayTeamX: (away.left + away.right) / 2,
                homeScoreX: charX(scoreEl, scoreText.indexOf('2')),
                awayScoreX: charX(scoreEl, scoreText.lastIndexOf('1')),
                scoreText,
                pillHomeX: pillScore ? charX(pillScore, pillText.indexOf('2')) : null,
                pillAwayX: pillScore ? charX(pillScore, pillText.lastIndexOf('1')) : null,
                pillText,
            };
        }"""
    )

    assert data["homeScoreX"] is not None and data["awayScoreX"] is not None, data
    if lang == "ar":
        assert data["homeTeamX"] > data["awayTeamX"], f"Domicile doit être à droite : {data}"
        assert data["homeScoreX"] > data["awayScoreX"], (
            f"Le chiffre domicile doit être du côté domicile (droite) : {data}"
        )
    else:
        assert data["homeTeamX"] < data["awayTeamX"], f"Domicile doit être à gauche : {data}"
        assert data["homeScoreX"] < data["awayScoreX"], (
            f"Le chiffre domicile doit être du côté domicile (gauche) : {data}"
        )

    if data["pillHomeX"] is not None and data["pillAwayX"] is not None:
        if lang == "ar":
            assert data["pillHomeX"] > data["pillAwayX"], f"Bandeau RTL incohérent : {data}"
        else:
            assert data["pillHomeX"] < data["pillAwayX"], f"Bandeau LTR incohérent : {data}"

    assert_page_ok(page, logs, api, lang, width)


# ---------------------------------------------------------------------------
# BUG documenté (test volontairement en échec tant que le code n'est pas corrigé)
# ---------------------------------------------------------------------------

def test_bug_ticker_clone_links_should_not_be_tabbable(open_page, api):
    """Les pastilles du bandeau sont devenues des liens <a> (js/app.js
    ribbonPillMarkup), mais tickerAddClones (js/app.js ~l.3038-3050) ne pose
    tabindex="-1" que sur les <button> des clones. Les <a href> clonés
    restent donc focusables au clavier alors que leur conteneur est
    aria-hidden="true" (doublons de l'ordre de tabulation, focus sur du
    contenu masqué aux lecteurs d'écran).
    """
    page, logs = open_page(api, "fr", 1280, "/index.html")
    page.wait_for_selector("#fixtures .match-row")
    wait_ribbon_visible(page)
    page.wait_for_selector("#ticker-toggle:not([hidden])")
    page.wait_for_selector("#scores-ribbon-list .score-pill--clone")

    clone_links = page.eval_on_selector_all(
        "#scores-ribbon-list .score-pill--clone a[href]",
        """els => els.map(a => ({
            href: a.getAttribute('href'),
            tabindex: a.getAttribute('tabindex'),
            insideAriaHidden: !!a.closest('[aria-hidden="true"]'),
        }))""",
    )
    assert clone_links, "Aucun clone avec lien : le bandeau aurait dû déborder"
    assert all(c["insideAriaHidden"] for c in clone_links)
    offenders = [c for c in clone_links if c["tabindex"] != "-1"]
    assert not offenders, (
        "BUG js/app.js (tickerAddClones) : les liens <a href> des clones du "
        "ticker (aria-hidden=true) restent tabulables ; seuls les <button> "
        f"reçoivent tabindex=-1. Exemples : {offenders[:3]}"
    )


# ---------------------------------------------------------------------------
# Noms d'usage réels (65/66) : ticker AR complet, lignes FR
# ---------------------------------------------------------------------------

def test_club_names_manchester_in_arabic_ticker_and_french_rows(open_page, api):
    """Avec les identifiants réels 66 et 65 (Manchester United / City) :
    - en arabe, la barre défilante affiche les deux noms complets traduits
      par js/club-names.js et ils sont différents ;
    - en français, les lignes de la liste affichent les noms complets.
    """
    ar_page, ar_logs = open_page(api, "ar", 1280, "/index.html")
    ar_page.wait_for_selector("#fixtures .match-row")
    wait_ribbon_visible(ar_page)
    ar_pill = ar_page.locator(
        '#scores-ribbon-list .score-pill:not(.score-pill--clone)'
        ' .score-pill__btn[data-match-id="9013"]'
    )
    ar_pill.wait_for()
    ar_names = ar_pill.locator(".score-pill__team").all_inner_texts()
    ar_names = [name.strip() for name in ar_names]
    assert ar_names == ["مانشستر يونايتد", "مانشستر سيتي"], ar_names
    assert ar_names[0] != ar_names[1]
    ar_label = ar_pill.get_attribute("aria-label") or ""
    assert "مانشستر يونايتد" in ar_label and "مانشستر سيتي" in ar_label
    assert_page_ok(ar_page, ar_logs, api, "ar", 1280)

    fr_page, fr_logs = open_page(api, "fr", 1280, "/index.html")
    fr_row = fr_page.locator('#fixtures .match-row[data-match-id="9013"]')
    fr_row.wait_for()
    fr_names = [
        name.strip()
        for name in fr_row.locator(".match-row__team-name").all_inner_texts()
    ]
    assert fr_names == ["Manchester United", "Manchester City"], fr_names
    assert_page_ok(fr_page, fr_logs, api, "fr", 1280)


# ---------------------------------------------------------------------------
# Barre défilante : l'heure d'un match programmé n'apparaît qu'une fois
# ---------------------------------------------------------------------------

def test_scheduled_match_time_appears_once_in_ticker(open_page, api):
    page, logs = open_page(api, "fr", 1280, "/index.html")
    page.wait_for_selector("#fixtures .match-row")
    wait_ribbon_visible(page)

    pill = page.locator(
        '#scores-ribbon-list .score-pill:not(.score-pill--clone)'
        ' .score-pill__btn[data-match-id="9004"]'
    )
    pill.wait_for()
    info = pill.evaluate(
        """el => ({
            text: el.textContent || '',
            aria: el.getAttribute('aria-label') || '',
        })"""
    )
    assert info["text"].count("20:00") == 1, info
    assert info["aria"].count("20:00") == 1, info
    assert "20:00" in info["text"]

    assert_page_ok(page, logs, api, "fr", 1280)
