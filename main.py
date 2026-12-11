import time
from datetime import date, timedelta
import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI(title="API Football Temps Réel")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

API_KEY = "b4024afc48f247e49a641358c9fdc42c"
BASE_URL = "https://api.football-data.org/v4"

CACHE_SCORES = {"timestamp": 0, "data": []}
CACHE_STANDINGS = {}

class MatchScore(BaseModel):
    id: int
    competition: str
    home_team: str
    away_team: str
    home_score: int | None
    away_score: int | None
    status: str

class StandingRow(BaseModel):
    position: int
    team: str
    played: int
    won: int
    draw: int
    lost: int
    goal_diff: int
    points: int

def traduire_statut(status: str, lang: str) -> str:
    traductions = {
        "IN_PLAY": {"fr": "En direct", "en": "Live", "ar": "مباشر"},
        "PAUSED": {"fr": "Mi-temps", "en": "HT", "ar": "استراحة"},
        "FINISHED": {"fr": "Terminé", "en": "FT", "ar": "انتهت"},
        "SCHEDULED": {"fr": "À venir", "en": "Upcoming", "ar": "لم تبدأ"},
        "TIMED": {"fr": "À venir", "en": "Upcoming", "ar": "لم تبدأ"},
    }
    return traductions.get(status, {}).get(lang, status)

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/api/scores", response_model=list[MatchScore])
async def get_scores(lang: str = "fr"):
    maintenant = time.time()
    if not CACHE_SCORES["data"] or (maintenant - CACHE_SCORES["timestamp"] > 120):
        headers = {"X-Auth-Token": API_KEY}
        async with httpx.AsyncClient(timeout=10.0) as client:
            debut = (date.today() - timedelta(days=3)).isoformat()
        fin = (date.today() + timedelta(days=4)).isoformat()
        headers = {"X-Auth-Token": API_KEY}
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(
                f"{BASE_URL}/matches",
                headers=headers,
                params={"dateFrom": debut, "dateTo": fin},
            )
            r.raise_for_status()
            CACHE_SCORES["data"] = r.json().get("matches", [])
            CACHE_SCORES["timestamp"] = maintenant


    resultat = []
    for m in CACHE_SCORES["data"]:
        score = m.get("score", {}).get("fullTime", {})
        resultat.append(
            MatchScore(
                id=m["id"],
                competition=m["competition"]["name"],
                home_team=m["homeTeam"].get("shortName") or m["homeTeam"]["name"],
                away_team=m["awayTeam"].get("shortName") or m["awayTeam"]["name"],
                home_score=score.get("home"),
                away_score=score.get("away"),
                status=traduire_statut(m.get("status", "TIMED"), lang),
            )
        )
    return resultat

# Codes ligues : PL (Premier League), FL1 (Ligue 1), PD (La Liga), SA (Serie A), BL1 (Bundesliga), CL (Champions League)
@app.get("/api/standings/{league_code}", response_model=list[StandingRow])
async def get_standings(league_code: str = "PL"):
    maintenant = time.time()
    code = league_code.upper()
    if code not in CACHE_STANDINGS or (maintenant - CACHE_STANDINGS[code]["timestamp"] > 1800):
        headers = {"X-Auth-Token": API_KEY}
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(f"{BASE_URL}/competitions/{code}/standings", headers=headers)
            r.raise_for_status()
            tables = r.json().get("standings", [])
            CACHE_STANDINGS[code] = {
                "timestamp": maintenant,
                "data": tables[0]["table"] if tables else [],
            }

    return [
        StandingRow(
            position=row["position"],
            team=row["team"].get("shortName") or row["team"]["name"],
            played=row["playedGames"],
            won=row["won"],
            draw=row["draw"],
            lost=row["lost"],
            goal_diff=row["goalDifference"],
            points=row["points"],
        )
        for row in CACHE_STANDINGS[code]["data"]
    ]
