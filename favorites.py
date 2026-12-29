"""Favoris Pitchside (équipes + compétitions) stockés par compte."""

from __future__ import annotations

import json
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import delete, select

import auth
import db

router = APIRouter(prefix="/api/favorites", tags=["favorites"])

MAX_TEAMS = 30
MAX_COMPETITIONS = 20
TEAM_NAME_MAX_LENGTH = 80
TEAM_ID_MAX = 2_147_483_647
COMPETITION_CODE_RE = re.compile(r"[A-Z0-9]{2,4}")


def _validation_error(message: str) -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={"code": "VALIDATION", "message": message},
    )


def _require_user_id(request: Request) -> int:
    token = auth._extract_bearer_token(request)
    return auth._read_user_id_from_token(token)


async def _read_json_body(request: Request) -> Any:
    """Lit le corps JSON brut (les erreurs de format deviennent VALIDATION)."""
    # Authentification évaluée avant la lecture du corps afin que le 401
    # TOKEN_INVALID garde la priorité sur une erreur de format.
    await run_in_threadpool(_require_user_id, request)
    raw = await request.body()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise _validation_error("Le corps de la requête est invalide.") from None


def _validate_payload(payload: Any) -> tuple[list[tuple[int, str]], list[str]]:
    """Valide le corps PUT et renvoie (teams [(id, name)], competitions)."""
    if not isinstance(payload, dict):
        raise _validation_error("Le corps de la requête doit être un objet JSON.")

    raw_teams = payload.get("teams", [])
    if not isinstance(raw_teams, list):
        raise _validation_error("Le champ teams doit être une liste.")
    # Bornes appliquées sur la liste fournie (avant déduplication) : une liste
    # surdimensionnée est refusée même si elle ne contient que des doublons.
    if len(raw_teams) > MAX_TEAMS:
        raise _validation_error(f"Maximum {MAX_TEAMS} équipes favorites.")

    teams: list[tuple[int, str]] = []
    seen_team_ids: set[int] = set()
    for item in raw_teams:
        if not isinstance(item, dict):
            raise _validation_error(
                "Chaque équipe favorite doit être un objet {id, name}."
            )
        team_id = item.get("id")
        if (
            isinstance(team_id, bool)
            or not isinstance(team_id, int)
            or team_id < 1
            or team_id > TEAM_ID_MAX
        ):
            raise _validation_error("Identifiant d'équipe invalide.")
        name = item.get("name")
        if not isinstance(name, str):
            raise _validation_error("Nom d'équipe invalide.")
        cleaned_name = name.strip()
        if not cleaned_name or len(cleaned_name) > TEAM_NAME_MAX_LENGTH:
            raise _validation_error(
                "Le nom d'équipe doit contenir entre 1 et 80 caractères."
            )
        if team_id in seen_team_ids:
            continue
        seen_team_ids.add(team_id)
        teams.append((team_id, cleaned_name))

    raw_competitions = payload.get("competitions", [])
    if not isinstance(raw_competitions, list):
        raise _validation_error("Le champ competitions doit être une liste.")
    if len(raw_competitions) > MAX_COMPETITIONS:
        raise _validation_error(f"Maximum {MAX_COMPETITIONS} compétitions favorites.")

    competitions: list[str] = []
    seen_competitions: set[str] = set()
    for code in raw_competitions:
        if not isinstance(code, str) or COMPETITION_CODE_RE.fullmatch(code) is None:
            raise _validation_error("Code de compétition invalide.")
        if code in seen_competitions:
            continue
        seen_competitions.add(code)
        competitions.append(code)

    return teams, competitions


def _favorites_response(
    teams: list[tuple[int, str]],
    competitions: list[str],
) -> dict[str, Any]:
    return {
        "favorites": {
            "teams": [{"id": team_id, "name": name} for team_id, name in teams],
            "competitions": list(competitions),
        }
    }


@router.get("")
def get_favorites(request: Request) -> dict[str, Any]:
    user_id = _require_user_id(request)
    with db.session_scope() as session:
        if session.get(db.User, user_id) is None:
            raise auth._token_invalid_error()
        rows = session.scalars(
            select(db.UserFavorite)
            .where(db.UserFavorite.user_id == user_id)
            .order_by(db.UserFavorite.id.asc())
        ).all()

    teams: list[tuple[int, str]] = []
    competitions: list[str] = []
    for row in rows:
        if row.kind == "team":
            try:
                team_id = int(row.ref)
            except (TypeError, ValueError):
                continue
            teams.append((team_id, row.label or ""))
        elif row.kind == "competition":
            competitions.append(row.ref)
    return _favorites_response(teams, competitions)


@router.put("")
def put_favorites(
    request: Request,
    payload: Any = Depends(_read_json_body),
) -> dict[str, Any]:
    user_id = _require_user_id(request)
    with db.session_scope() as session:
        if session.get(db.User, user_id) is None:
            raise auth._token_invalid_error()

        teams, competitions = _validate_payload(payload)

        # Remplacement atomique de l'ensemble des favoris du compte.
        session.execute(
            delete(db.UserFavorite).where(db.UserFavorite.user_id == user_id)
        )
        for team_id, name in teams:
            session.add(
                db.UserFavorite(
                    user_id=user_id,
                    kind="team",
                    ref=str(team_id),
                    label=name,
                )
            )
        for code in competitions:
            session.add(
                db.UserFavorite(
                    user_id=user_id,
                    kind="competition",
                    ref=code,
                    label=None,
                )
            )

    return _favorites_response(teams, competitions)
