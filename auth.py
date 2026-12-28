"""Authentification Pitchside : inscription, connexion et jeton JWT."""

from __future__ import annotations

import logging
import os
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    ValidationError,
    field_validator,
)
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

import db

logger = logging.getLogger("pitchside.auth")

router = APIRouter(prefix="/api/auth", tags=["auth"])

JWT_ALGORITHM = "HS256"
JWT_EXPIRATION = timedelta(days=7)
JWT_MIN_SECRET_LENGTH = 32

_password_hasher = PasswordHasher()
# Faux hash pré-calculé au chargement du module pour égaliser le temps de réponse
# entre un e-mail inconnu et un mauvais mot de passe.
_DUMMY_PASSWORD_HASH = _password_hasher.hash(secrets.token_urlsafe(24))

_fallback_secret_lock = threading.Lock()
_fallback_jwt_secret: str | None = None

def _env_positive_int(name: str, default: int) -> int:
    """Lit un entier d'environnement borné à >= 1, avec repli sûr sur default."""
    raw = os.getenv(name, str(default))
    try:
        value = int(raw)
    except (TypeError, ValueError):
        logger.warning(
            "Valeur invalide pour %s (%r) : repli sur %d.", name, raw, default
        )
        value = default
    return max(1, value)


RATE_LIMIT_MAX_FAILURES = 5
RATE_LIMIT_WINDOW_SECONDS = 15 * 60
RATE_LIMIT_PURGE_INTERVAL_SECONDS = 60

REGISTER_RATE_LIMIT_MAX = _env_positive_int("REGISTER_RATE_LIMIT_MAX", 5)
REGISTER_RATE_LIMIT_WINDOW_SECONDS = _env_positive_int(
    "REGISTER_RATE_LIMIT_WINDOW_SECONDS", 3600
)
# La purge est faite par clé selon son namespace (login : 15 min, inscription :
# 1 h par défaut) dans _purge_rate_limit_locked.

_rate_limit_lock = threading.Lock()
_login_failures: dict[tuple[str, str], list[float]] = {}
_last_rate_limit_purge = time.monotonic()


# ---------------------------------------------------------------------------
# Modèles de requête
# ---------------------------------------------------------------------------


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: Optional[str] = None

    @field_validator("email", mode="before")
    @classmethod
    def _normalize_email(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("display_name", mode="before")
    @classmethod
    def _normalize_display_name(cls, value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Le pseudo doit être une chaîne de caractères.")
        cleaned = value.strip()
        if not cleaned:
            return None
        if len(cleaned) < 2 or len(cleaned) > 30:
            raise ValueError("Le pseudo doit contenir entre 2 et 30 caractères.")
        return cleaned


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    email: EmailStr
    # Le formulaire de connexion ne bloque pas sur la longueur : le backend
    # tranche en INVALID_CREDENTIALS. On garde uniquement une borne anti-abus.
    password: str = Field(min_length=1, max_length=1024)

    @field_validator("email", mode="before")
    @classmethod
    def _normalize_email(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class DeleteAccountRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    password: str = Field(min_length=1, max_length=1024)


# ---------------------------------------------------------------------------
# Erreurs
# ---------------------------------------------------------------------------


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _email_taken_error() -> HTTPException:
    return _error(409, "EMAIL_TAKEN", "Cette adresse e-mail est déjà utilisée.")


def _invalid_credentials_error() -> HTTPException:
    return _error(401, "INVALID_CREDENTIALS", "E-mail ou mot de passe incorrect.")


def _token_invalid_error() -> HTTPException:
    return _error(401, "TOKEN_INVALID", "Session invalide ou expirée. Reconnecte-toi.")


def _invalid_password_error() -> HTTPException:
    return _error(403, "INVALID_PASSWORD", "Mot de passe incorrect.")


def _rate_limited_error() -> HTTPException:
    return _error(429, "RATE_LIMITED", "Trop de tentatives. Réessaie dans quelques minutes.")


# ---------------------------------------------------------------------------
# JWT
# ---------------------------------------------------------------------------


def _current_app_env() -> str:
    return (os.getenv("APP_ENV") or "production").strip().lower()


def validate_jwt_configuration() -> None:
    """Vérifie JWT_SECRET hors development/test (appelé au démarrage)."""
    secret = (os.getenv("JWT_SECRET") or "").strip()
    if not secret:
        raise RuntimeError("La variable JWT_SECRET est absente (obligatoire en production).")
    if len(secret) < JWT_MIN_SECRET_LENGTH:
        raise RuntimeError(
            f"La variable JWT_SECRET doit contenir au moins {JWT_MIN_SECRET_LENGTH} caractères."
        )


def _get_jwt_secret() -> str:
    secret = (os.getenv("JWT_SECRET") or "").strip()
    if secret:
        return secret
    app_env = _current_app_env()
    if app_env not in {"test", "development"}:
        raise RuntimeError("La variable JWT_SECRET est absente.")
    global _fallback_jwt_secret
    with _fallback_secret_lock:
        if _fallback_jwt_secret is None:
            _fallback_jwt_secret = secrets.token_urlsafe(32)
            logger.warning(
                "JWT_SECRET absent en environnement %s : clé éphémère générée pour ce processus.",
                app_env,
            )
        return _fallback_jwt_secret


def create_access_token(user_id: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int((now + JWT_EXPIRATION).timestamp()),
    }
    return jwt.encode(payload, _get_jwt_secret(), algorithm=JWT_ALGORITHM)


def _read_user_id_from_token(token: str) -> int:
    try:
        payload = jwt.decode(
            token,
            _get_jwt_secret(),
            algorithms=[JWT_ALGORITHM],
            options={"require": ["exp", "sub"]},
        )
        subject = payload.get("sub")
        if not isinstance(subject, str) or not subject.isdigit():
            raise ValueError("Sujet du jeton invalide.")
        user_id = int(subject)
        if user_id <= 0:
            raise ValueError("Sujet du jeton invalide.")
        return user_id
    except (jwt.PyJWTError, ValueError, TypeError):
        raise _token_invalid_error()


def _extract_bearer_token(request: Request) -> str:
    header = request.headers.get("Authorization")
    if not header:
        raise _token_invalid_error()
    parts = header.strip().split()
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1]:
        raise _token_invalid_error()
    return parts[1]


# ---------------------------------------------------------------------------
# Mots de passe (Argon2)
# ---------------------------------------------------------------------------


def _hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def _verify_password(password_hash: str, password: str) -> tuple[bool, str | None]:
    try:
        if not _password_hasher.verify(password_hash, password):
            return False, None
        new_hash = _password_hasher.hash(password) if _password_hasher.check_needs_rehash(password_hash) else None
        return True, new_hash
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False, None


def _verify_dummy_password(password: str) -> None:
    try:
        _password_hasher.verify(_DUMMY_PASSWORD_HASH, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        pass


# ---------------------------------------------------------------------------
# Limitation des tentatives (connexion et inscription)
# ---------------------------------------------------------------------------


def _maybe_purge_rate_limit_locked(now: float) -> None:
    global _last_rate_limit_purge
    if (
        now - _last_rate_limit_purge >= RATE_LIMIT_PURGE_INTERVAL_SECONDS
        or len(_login_failures) > 10_000
    ):
        _purge_rate_limit_locked(now)
        _last_rate_limit_purge = now


def _purge_rate_limit_locked(now: float) -> None:
    expired_keys: list[tuple[str, str]] = []
    for key, timestamps in _login_failures.items():
        window_seconds = (
            REGISTER_RATE_LIMIT_WINDOW_SECONDS
            if key[0] == "register"
            else RATE_LIMIT_WINDOW_SECONDS
        )
        cutoff = now - window_seconds
        fresh = [ts for ts in timestamps if ts > cutoff]
        if fresh:
            _login_failures[key] = fresh
        else:
            expired_keys.append(key)
    for key in expired_keys:
        _login_failures.pop(key, None)


def _fresh_timestamps_locked(
    key: tuple[str, str], now: float, window_seconds: float
) -> list[float]:
    """Filtre et compacte les horodatages encore dans la fenêtre (verrou tenu)."""
    timestamps = _login_failures.get(key)
    if not timestamps:
        return []
    cutoff = now - window_seconds
    fresh = [ts for ts in timestamps if ts > cutoff]
    if fresh:
        _login_failures[key] = fresh
    else:
        _login_failures.pop(key, None)
    return fresh


def _check_rate_limit(
    key: tuple[str, str], *, max_entries: int, window_seconds: float
) -> None:
    now = time.monotonic()
    with _rate_limit_lock:
        _maybe_purge_rate_limit_locked(now)
        fresh = _fresh_timestamps_locked(key, now, window_seconds)
        if len(fresh) >= max_entries:
            raise _rate_limited_error()


def _record_rate_limit_entry(
    key: tuple[str, str], *, max_entries: int, window_seconds: float
) -> None:
    now = time.monotonic()
    with _rate_limit_lock:
        _maybe_purge_rate_limit_locked(now)
        timestamps = _fresh_timestamps_locked(key, now, window_seconds)
        timestamps.append(now)
        if len(timestamps) > max_entries * 2:
            timestamps = timestamps[-max_entries:]
        _login_failures[key] = timestamps


def _check_and_record_rate_limit(
    key: tuple[str, str], *, max_entries: int, window_seconds: float
) -> None:
    """Vérifie puis enregistre une tentative en une seule section critique."""
    now = time.monotonic()
    with _rate_limit_lock:
        _maybe_purge_rate_limit_locked(now)
        fresh = _fresh_timestamps_locked(key, now, window_seconds)
        if len(fresh) >= max_entries:
            raise _rate_limited_error()
        fresh.append(now)
        _login_failures[key] = fresh


def _check_login_rate_limit(key: tuple[str, str]) -> None:
    _check_rate_limit(
        key,
        max_entries=RATE_LIMIT_MAX_FAILURES,
        window_seconds=RATE_LIMIT_WINDOW_SECONDS,
    )


def _record_login_failure(key: tuple[str, str]) -> None:
    _record_rate_limit_entry(
        key,
        max_entries=RATE_LIMIT_MAX_FAILURES,
        window_seconds=RATE_LIMIT_WINDOW_SECONDS,
    )


def _check_and_record_register_rate_limit(key: tuple[str, str]) -> None:
    _check_and_record_rate_limit(
        key,
        max_entries=REGISTER_RATE_LIMIT_MAX,
        window_seconds=REGISTER_RATE_LIMIT_WINDOW_SECONDS,
    )


def _reset_login_rate_limit(key: tuple[str, str]) -> None:
    with _rate_limit_lock:
        _login_failures.pop(key, None)


def _client_ip(request: Request) -> str:
    # Railway (edge public) écrase X-Forwarded-For et recommande X-Real-IP
    # pour le rate limiting par IP. On le préfère donc quand il est fourni,
    # puis on retombe exactement sur l'ancien traitement X-Forwarded-For.
    real_ip = request.headers.get("x-real-ip")
    if real_ip is not None:
        cleaned_real_ip = real_ip.strip()
        if cleaned_real_ip:
            return cleaned_real_ip
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for is not None:
        parts = [part.strip() for part in forwarded_for.split(",")]
        non_empty_parts = [part for part in parts if part]
        if non_empty_parts:
            return non_empty_parts[-1]
    client = request.client
    if client is not None and getattr(client, "host", None):
        return client.host
    return "unknown"


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("/register", status_code=201)
def register(request: Request, payload: RegisterRequest) -> dict[str, Any]:
    register_rate_key = ("register", _client_ip(request))
    # Vérifié et enregistré avant toute requête DB et tout hachage Argon2.
    _check_and_record_register_rate_limit(register_rate_key)

    try:
        with db.session_scope() as session:
            existing_id = session.scalar(
                select(db.User.id).where(db.User.email == payload.email)
            )
            if existing_id is not None:
                raise _email_taken_error()
            user = db.User(
                email=payload.email,
                password_hash=_hash_password(payload.password),
                display_name=payload.display_name,
            )
            session.add(user)
            session.flush()
            user_id = user.id
            user_email = user.email
            user_display_name = user.display_name
    except IntegrityError:
        raise _email_taken_error() from None

    token = create_access_token(user_id)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user_id,
            "email": user_email,
            "display_name": user_display_name,
        },
    }


@router.post("/login")
def login(request: Request, payload: LoginRequest) -> dict[str, Any]:
    rate_key = (_client_ip(request), payload.email.strip().lower())
    # Vérifié avant tout hachage (et donc avant de révéler quoi que ce soit).
    _check_login_rate_limit(rate_key)

    with db.session_scope() as session:
        user = session.scalar(select(db.User).where(db.User.email == payload.email))
        if user is None:
            _verify_dummy_password(payload.password)
            _record_login_failure(rate_key)
            raise _invalid_credentials_error()

        valid, new_hash = _verify_password(user.password_hash, payload.password)
        if not valid:
            _record_login_failure(rate_key)
            raise _invalid_credentials_error()

        if new_hash is not None:
            user.password_hash = new_hash

        user_id = user.id
        user_email = user.email
        user_display_name = user.display_name

    _reset_login_rate_limit(rate_key)
    token = create_access_token(user_id)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user_id,
            "email": user_email,
            "display_name": user_display_name,
        },
    }


@router.get("/me")
def me(request: Request) -> dict[str, Any]:
    token = _extract_bearer_token(request)
    user_id = _read_user_id_from_token(token)
    with db.session_scope() as session:
        user = session.get(db.User, user_id)
        if user is None:
            raise _token_invalid_error()
        user_payload = {
            "id": user.id,
            "email": user.email,
            "display_name": user.display_name,
        }
    return {"user": user_payload}


async def _read_raw_body(request: Request) -> bytes:
    return await request.body()


@router.post("/delete", status_code=204)
def delete_account(request: Request, raw_body: bytes = Depends(_read_raw_body)) -> Response:
    token = _extract_bearer_token(request)
    user_id = _read_user_id_from_token(token)
    rate_key = ("delete", str(user_id))

    with db.session_scope() as session:
        user = session.get(db.User, user_id)
        if user is None:
            raise _token_invalid_error()

        # Limite vérifiée avant toute validation de corps et tout hachage Argon2.
        _check_rate_limit(
            rate_key,
            max_entries=RATE_LIMIT_MAX_FAILURES,
            window_seconds=RATE_LIMIT_WINDOW_SECONDS,
        )

        # Corps validé manuellement APRÈS l'authentification et l'existence du
        # compte : le 401/le 429 gardent la priorité sur une erreur de format.
        try:
            payload = DeleteAccountRequest.model_validate_json(raw_body)
        except ValidationError:
            raise _error(
                422,
                "VALIDATION",
                "Le mot de passe doit contenir entre 1 et 1024 caractères.",
            ) from None

        valid, _ = _verify_password(user.password_hash, payload.password)
        if not valid:
            _record_rate_limit_entry(
                rate_key,
                max_entries=RATE_LIMIT_MAX_FAILURES,
                window_seconds=RATE_LIMIT_WINDOW_SECONDS,
            )
            raise _invalid_password_error()

        # Suppression atomique : favoris puis compte dans la même transaction.
        session.execute(
            delete(db.UserFavorite).where(db.UserFavorite.user_id == user_id)
        )
        session.delete(user)

    _reset_login_rate_limit(rate_key)
    return Response(status_code=204)
