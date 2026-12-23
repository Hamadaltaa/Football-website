"""
Pitchside — API backend (football-data.org v4 / FastAPI)

Variables d'environnement :
  FOOTBALL_DATA_API_KEY  Clé football-data.org v4 (obligatoire en production)
  API_BASE_URL           Par défaut https://api.football-data.org/v4
  APP_ENV                production / development / test
  CORS_ORIGINS           Origines séparées par des virgules
  REQUEST_TIMEOUT        Timeout HTTP en secondes (défaut 12)
  API_MIN_INTERVAL       Intervalle minimum entre appels API (défaut 7.0 s)
  CACHE_TTL_FIXTURES     Cache des matchs (défaut 60 s)
  CACHE_TTL_STANDINGS    Cache des classements (défaut 21600 s)
  METRICS_TOKEN          Jeton attendu dans l'en-tête X-Metrics-Token pour GET /metrics.
                         Si absent ou vide, /metrics répond 404 (route non exposée).
  LOG_LEVEL              Niveau de journalisation (défaut INFO)
  CACHE_PURGE_INTERVAL   Intervalle de purge du cache en secondes (défaut 300)
  CACHE_STALE_TTL        Durée de conservation des données expirées en secondes (défaut 3600)
  PURGE_MAX_CONSECUTIVE_FAILURES / PURGE_MAX_FAILURES  Nombre max d'échecs consécutifs de purge (défaut 3)
  BACKGROUND_STOP_TIMEOUT  Timeout d'arrêt des tâches de fond en secondes (défaut 5)

Ce fichier n'embarque aucune clé secrète. Configure FOOTBALL_DATA_API_KEY et METRICS_TOKEN dans Railway.
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import os
import time
import urllib.parse
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, AsyncIterator
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import auth
import competitions as competitions_catalog
import db
import favorites
from provider.base import (
    ProviderAccessDenied,
    ProviderBadResponse,
    ProviderError,
    ProviderMatch,
    ProviderRateLimited,
    ProviderStandings,
    ProviderUnavailable,
)
from provider.football_data import FootballDataProvider

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("pitchside")

API_BASE_URL = os.getenv("API_BASE_URL", "https://api.football-data.org/v4").rstrip("/")
API_KEY = os.getenv("FOOTBALL_DATA_API_KEY", "").strip()
APP_ENV = os.getenv("APP_ENV", "production").lower()
CASABLANCA_TZ = ZoneInfo("Africa/Casablanca")
REQUEST_TIMEOUT = float(os.getenv("REQUEST_TIMEOUT", "12"))
API_MIN_INTERVAL = max(0.0, float(os.getenv("API_MIN_INTERVAL", "7.0")))

FIXTURES_TTL = max(5, int(os.getenv("CACHE_TTL_FIXTURES", "60")))
STANDINGS_TTL = max(60, int(os.getenv("CACHE_TTL_STANDINGS", "21600")))
CACHE_PURGE_INTERVAL = max(30, int(os.getenv("CACHE_PURGE_INTERVAL", "300")))
CACHE_STALE_TTL = max(0, int(os.getenv("CACHE_STALE_TTL", "3600")))
PURGE_MAX_FAILURES = max(
    1,
    int(os.getenv("PURGE_MAX_CONSECUTIVE_FAILURES", os.getenv("PURGE_MAX_FAILURES", "3"))),
)
BACKGROUND_STOP_TIMEOUT = max(1.0, float(os.getenv("BACKGROUND_STOP_TIMEOUT", "5")))

CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "https://hamadaltaa.github.io,http://localhost:5500,http://127.0.0.1:5500",
    ).split(",")
    if origin.strip()
]

# Compétitions disponibles sur le plan gratuit football-data.org. Retirées car refusées par le plan gratuit : SD, SB, BL2, FL2, EL, ECL (à rétablir avec un plan payant).
# IDs football-data.org v4. À ajuster dans ce dictionnaire si le fournisseur modifie son catalogue.
COMPETITIONS: dict[str, dict[str, Any]] = {
    "PL": {"id": 2021, "name": "Premier League", "country": "England"},
    "DED": {"id": 2003, "name": "Eredivisie", "country": "Netherlands"},    "PD": {"id": 2014, "name": "La Liga", "country": "Spain"},
    "SA": {"id": 2019, "name": "Serie A", "country": "Italy"},
    "BL1": {"id": 2002, "name": "Bundesliga", "country": "Germany"},
    "FL1": {"id": 2015, "name": "Ligue 1", "country": "France"},
    "CL": {"id": 2001, "name": "UEFA Champions League", "country": "World"},
}


@dataclass
class CacheEntry:
    value: Any
    expires_at: float
    stale_until: float


class TTLCache:
    """Cache mémoire avec fenêtre stale-if-error bornée."""

    def __init__(self) -> None:
        self._items: dict[str, CacheEntry] = {}
        self._lock = asyncio.Lock()

    async def get(self, key: str) -> Any | None:
        async with self._lock:
            entry = self._items.get(key)
            if entry is None or entry.expires_at <= time.monotonic():
                return None
            return entry.value

    async def get_stale(self, key: str) -> Any | None:
        async with self._lock:
            entry = self._items.get(key)
            now = time.monotonic()
            if entry is None or entry.expires_at > now or entry.stale_until <= now:
                return None
            return entry.value

    async def set(self, key: str, value: Any, ttl: int, stale_ttl: int = CACHE_STALE_TTL) -> None:
        now = time.monotonic()
        async with self._lock:
            self._items[key] = CacheEntry(value, now + ttl, now + ttl + max(0, stale_ttl))

    async def purge_expired(self) -> int:
        now = time.monotonic()
        async with self._lock:
            expired = [key for key, item in self._items.items() if item.stale_until <= now]
            for key in expired:
                self._items.pop(key, None)
            return len(expired)

    async def clear(self) -> None:
        async with self._lock:
            self._items.clear()

    async def size(self) -> int:
        async with self._lock:
            return len(self._items)


class Metrics:
    """Compteurs protégés contre les mises à jour concurrentes."""
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._values = {"cache_hits": 0, "cache_misses": 0, "upstream_success": 0, "stale_fallbacks": 0}
        self.started_at = datetime.now(timezone.utc).isoformat()

    async def increment(self, name: str) -> None:
        async with self._lock:
            self._values[name] = self._values.get(name, 0) + 1

    async def snapshot(self) -> dict[str, Any]:
        async with self._lock:
            return {**self._values, "started_at": self.started_at}


class APIRequestLimiter:
    """Sérialise les requêtes sortantes et impose un délai minimum."""

    def __init__(self, min_interval: float) -> None:
        self.min_interval = min_interval
        self._lock = asyncio.Lock()
        self._last_request = 0.0

    async def wait_turn(self) -> None:
        async with self._lock:
            delay = self.min_interval - (time.monotonic() - self._last_request)
            if delay > 0:
                await asyncio.sleep(delay)
            self._last_request = time.monotonic()


class FootballDataClient:
    def __init__(self, client: httpx.AsyncClient, limiter: APIRequestLimiter) -> None:
        self.client = client
        self.limiter = limiter

    async def get(self, endpoint: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        await self.limiter.wait_turn()
        try:
            response = await self.client.get(endpoint, params=params)
            response.raise_for_status()
            payload = response.json()
        except httpx.TimeoutException as exc:
            logger.warning("football-data.org timeout endpoint=%s", endpoint)
            raise HTTPException(status_code=504, detail="Le fournisseur football ne répond pas à temps.") from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            logger.error("football-data.org HTTP error endpoint=%s status=%s", endpoint, status)
            if status == 429:
                raise HTTPException(status_code=503, detail="Limite temporaire du fournisseur atteinte.") from exc
            raise HTTPException(status_code=502, detail="Erreur du fournisseur football.") from exc
        except (httpx.RequestError, ValueError) as exc:
            logger.exception("football-data.org request/JSON error endpoint=%s", endpoint)
            raise HTTPException(status_code=502, detail="Réponse invalide du fournisseur football.") from exc

        return payload


async def cached_api_call(request: Request, key: str, ttl: int, endpoint: str, params: dict[str, Any] | None = None) -> tuple[dict[str, Any], bool]:
    """Retourne (payload, stale); stale uniquement si le fournisseur échoue."""
    cache: TTLCache = request.app.state.cache
    cached = await cache.get(key)
    if cached is not None:
        await request.app.state.metrics.increment("cache_hits")
        return cached, False
    await request.app.state.metrics.increment("cache_misses")
    api: FootballDataClient = request.app.state.api
    try:
        payload = await api.get(endpoint, params)
    except HTTPException:
        stale = await cache.get_stale(key)
        if stale is None:
            raise
        await request.app.state.metrics.increment("stale_fallbacks")
        logger.warning("Serving stale cache after provider failure key=%s", key)
        return stale, True
    await cache.set(key, payload, ttl)
    await request.app.state.metrics.increment("upstream_success")
    return payload, False


def _provider_http_error(exc: ProviderError) -> HTTPException:
    """Traduit les erreurs du provider en statuts/messages français du contrat public."""
    if isinstance(exc, ProviderRateLimited):
        return HTTPException(
            status_code=503,
            detail="Limite temporaire du fournisseur atteinte.",
        )
    if isinstance(exc, ProviderAccessDenied):
        return HTTPException(status_code=502, detail="Erreur du fournisseur football.")
    if isinstance(exc, ProviderBadResponse):
        return HTTPException(
            status_code=502,
            detail="Réponse invalide du fournisseur football.",
        )
    if isinstance(exc, ProviderUnavailable):
        message = str(exc).lower()
        if "temps" in message or "timeout" in message:
            return HTTPException(
                status_code=504,
                detail="Le fournisseur football ne répond pas à temps.",
            )
        if "réseau" in message or "network" in message:
            return HTTPException(
                status_code=502,
                detail="Réponse invalide du fournisseur football.",
            )
        return HTTPException(status_code=502, detail="Erreur du fournisseur football.")
    return HTTPException(status_code=502, detail="Erreur du fournisseur football.")


async def cached_provider_call(
    request: Request,
    key: str,
    ttl: int,
    fetcher: Callable[[], Awaitable[Any]],
) -> tuple[Any, str, bool]:
    """Retourne (données neutres, updated_at ISO UTC, stale).

    Les données et leur horodatage de dernière récupération réussie sont
    mis en cache ensemble. stale n'est vrai qu'après un échec provider suivi
    d'un repli borné sur une entrée périmée.
    """
    cache: TTLCache = request.app.state.cache
    cached = await cache.get(key)
    if cached is not None:
        await request.app.state.metrics.increment("cache_hits")
        return cached["data"], cached["updated_at"], False
    await request.app.state.metrics.increment("cache_misses")
    try:
        data = await fetcher()
    except ProviderError as exc:
        stale = await cache.get_stale(key)
        if stale is None:
            raise _provider_http_error(exc) from exc
        await request.app.state.metrics.increment("stale_fallbacks")
        logger.warning("Serving stale cache after provider failure key=%s", key)
        return stale["data"], stale["updated_at"], True
    updated_at = datetime.now(timezone.utc).isoformat()
    await cache.set(key, {"data": data, "updated_at": updated_at}, ttl)
    await request.app.state.metrics.increment("upstream_success")
    return data, updated_at, False


async def purge_loop(cache: TTLCache, interval: int, max_failures: int = PURGE_MAX_FAILURES) -> None:
    """Purge périodique; erreurs journalisées, retries bornés, annulation propagée."""
    failures = 0
    while True:
        try:
            await asyncio.sleep(interval)
            removed = await cache.purge_expired()
            failures = 0
            if removed:
                logger.info("Cache purge: %s entrées expirées supprimées", removed)
        except asyncio.CancelledError:
            logger.info("Tâche de purge annulée")
            raise
        except Exception:
            failures += 1
            logger.exception("Échec purge cache (%s/%s)", failures, max_failures)
            if failures >= max_failures:
                logger.critical("purge_loop arrêtée après %s échecs consécutifs", failures)
                raise
            backoff_seconds = min(2 ** failures, 30)
            logger.warning(
                "Nouvelle tentative de purge dans %.1f s (%s/%s échecs)",
                backoff_seconds, failures, max_failures,
            )
            await asyncio.sleep(backoff_seconds)


async def stop_background_task(task: asyncio.Task[Any], timeout: float) -> bool:
    """Annule une tâche et attend au plus timeout secondes.

    Retourne False si la tâche refuse de s'arrêter. L'appelant ne doit alors
    pas fermer les ressources utilisées par cette tâche.
    """
    if task.done():
        try:
            task.result()
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("La tâche de fond s'est terminée avec une erreur")
        return True

    task.cancel()
    try:
        _, pending = await asyncio.wait({task}, timeout=timeout)
    except asyncio.CancelledError:
        # L'arrêt de l'application a été interrompu par l'appelant.
        raise

    if pending:
        logger.critical(
            "La tâche de fond n'a pas répondu à l'annulation après %.1fs; "
            "les ressources qu'elle utilise doivent rester ouvertes.",
            timeout,
        )
        return False

    try:
        task.result()
    except asyncio.CancelledError:
        pass
    except Exception:
        logger.exception("La tâche de fond s'est terminée avec une erreur")
    return True


async def _shielded_http_close(client: httpx.AsyncClient) -> None:
    """Attend la fermeture du client même si le contexte appelant est annulé."""
    close_task = asyncio.create_task(client.aclose(), name="pitchside-http-client-close")
    try:
        await asyncio.shield(close_task)
    except asyncio.CancelledError:
        await asyncio.shield(close_task)
        raise


def _log_cleanup_task_result(task: asyncio.Task[Any]) -> None:
    if task.cancelled():
        logger.warning("Tâche de nettoyage différé annulée; vérifier que la fermeture a été reprise.")
        return
    error = task.exception()
    if error is not None:
        logger.error("Échec du nettoyage différé", exc_info=(type(error), error, error.__traceback__))


def _log_purge_task_result(task: asyncio.Task[Any], app: FastAPI) -> None:
    if task.cancelled():
        if getattr(app.state, "shutting_down", False):
            logger.info("purge_loop annulée pendant l'arrêt normal")
        else:
            logger.error("purge_loop annulée prématurément")
        return
    error = task.exception()
    if error is not None:
        logger.error("purge_loop s'est arrêtée avec une exception", exc_info=(type(error), error, error.__traceback__))
    elif not getattr(app.state, "shutting_down", False):
        logger.error("purge_loop s'est terminée prématurément sans exception")


async def _close_resources_after_task(
    task: asyncio.Task[Any], resources: AsyncExitStack, app: FastAPI | None = None
) -> None:
    """Ne ferme jamais les dépendances tant que le worker peut les utiliser."""
    try:
        await asyncio.shield(task)
    except asyncio.CancelledError:
        if not task.done():
            loop = asyncio.get_running_loop()
            def retry(_completed: asyncio.Task[Any]) -> None:
                followup = loop.create_task(
                    _close_resources_after_task(_completed, resources, app),
                    name="pitchside-deferred-cleanup-retry",
                )
                followup.add_done_callback(_log_cleanup_task_result)
            task.add_done_callback(retry)
            raise
    except Exception:
        logger.exception("Worker terminé en erreur avant le nettoyage différé")
    if task.done():
        await resources.aclose()
        if app is not None:
            app.state.unclosed_resources = None
            app.state.deferred_cleanup_task = None
        logger.info("Ressources différées fermées après la fin du worker")


async def _dispose_db_engine() -> None:
    try:
        db.dispose_engine()
    except Exception:
        logger.exception("Échec de la libération du moteur de base de données")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Initialise et ferme les ressources dans l'ordre inverse de création."""
    if not API_KEY and APP_ENV not in {"test", "development"}:
        raise RuntimeError("La variable FOOTBALL_DATA_API_KEY est absente.")
    if APP_ENV not in {"test", "development"}:
        auth.validate_jwt_configuration()

    resources = AsyncExitStack()
    await resources.__aenter__()
    # Garde l'AsyncExitStack vivant si un worker ne s'arrête pas immédiatement.
    # deferred_cleanup_task le ferme après la fin réelle du worker.
    app.state.unclosed_resources = None
    app.state.deferred_cleanup_task = None
    app.state.shutting_down = False
    app.state.metrics = Metrics()

    try:
        try:
            db.init_db()
        except Exception:
            db.dispose_engine()
            raise
        resources.push_async_callback(_dispose_db_engine)

        http_client = httpx.AsyncClient(
            base_url=API_BASE_URL,
            headers={"X-Auth-Token": API_KEY} if API_KEY else {},
            timeout=httpx.Timeout(REQUEST_TIMEOUT),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
        resources.push_async_callback(_shielded_http_close, http_client)

        cache = TTLCache()
        limiter = APIRequestLimiter(API_MIN_INTERVAL)
        app.state.http_client = http_client
        app.state.cache = cache
        app.state.api = FootballDataClient(http_client, limiter)

        provider = FootballDataProvider(
            base_url=API_BASE_URL,
            api_key=API_KEY,
            min_interval=API_MIN_INTERVAL,
            timeout=REQUEST_TIMEOUT,
        )
        resources.push_async_callback(provider.aclose)
        app.state.provider = provider

        purge_task = asyncio.create_task(
            purge_loop(cache, CACHE_PURGE_INTERVAL),
            name="pitchside-cache-purge",
        )
        app.state.purge_task = purge_task
        purge_task.add_done_callback(lambda completed: _log_purge_task_result(completed, app))

        yield
    finally:
        app.state.shutting_down = True
        task = getattr(app.state, "purge_task", None)
        if task is None:
            await resources.aclose()
        else:
            try:
                stopped = await stop_background_task(task, BACKGROUND_STOP_TIMEOUT)
            except asyncio.CancelledError:
                cleanup = asyncio.create_task(_close_resources_after_task(task, resources, app), name="pitchside-deferred-resource-cleanup")
                cleanup.add_done_callback(_log_cleanup_task_result)
                app.state.deferred_cleanup_task = cleanup
                app.state.unclosed_resources = resources
                raise
            if stopped:
                await resources.aclose()
            else:
                cleanup = asyncio.create_task(_close_resources_after_task(task, resources, app), name="pitchside-deferred-resource-cleanup")
                cleanup.add_done_callback(_log_cleanup_task_result)
                app.state.deferred_cleanup_task = cleanup
                app.state.unclosed_resources = resources
                logger.critical("Nettoyage différé programmé; ressources maintenues ouvertes jusqu'à la fin du worker.")


app = FastAPI(
    title="Pitchside API",
    description="API football pour le site Pitchside — données fournies par football-data.org v4.",
    version="1.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Accept", "Content-Type", "Authorization"],
    expose_headers=[
        "X-Pitchside-Cache",
        "X-Pitchside-Updated-At",
        "X-Pitchside-Poll-After",
    ],
)

app.include_router(auth.router)
app.include_router(favorites.router)


@app.middleware("http")
async def request_logging(request: Request, call_next):
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("Unhandled request error method=%s path=%s", request.method, request.url.path)
        raise
    elapsed_ms = (time.perf_counter() - started) * 1000
    logger.info(
        "request method=%s path=%s status=%s duration_ms=%.1f",
        request.method, request.url.path, response.status_code, elapsed_ms,
    )
    return response


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


def _auth_validation_message(exc: RequestValidationError, path: str = "") -> str:
    if path == "/api/auth/login" or path.rstrip("/").endswith("/login"):
        return "Vérifie les champs du formulaire."
    errors = exc.errors()
    if not errors:
        return "Les données fournies sont invalides."
    first = errors[0]
    location = first.get("loc", ())
    field = next((part for part in reversed(location) if isinstance(part, str)), "")
    error_type = str(first.get("type", ""))
    if error_type in {"json_invalid", "json_decode"}:
        return "Le corps de la requête est invalide."
    if field == "email":
        return "Adresse e-mail invalide."
    if field == "password":
        return "Le mot de passe doit contenir entre 8 et 128 caractères."
    if field == "display_name":
        return "Le pseudo doit contenir entre 2 et 30 caractères."
    if error_type == "missing":
        return "Un champ obligatoire est manquant."
    return "Les données fournies sont invalides."


@app.exception_handler(RequestValidationError)
async def auth_request_validation_exception_handler(request: Request, exc: RequestValidationError):
    path = request.url.path
    if path.startswith("/api/auth"):
        return JSONResponse(
            status_code=422,
            content={
                "detail": {
                    "code": "VALIDATION",
                    "message": _auth_validation_message(exc, path),
                }
            },
        )
    if path == "/api/favorites" or path.startswith("/api/favorites/"):
        return JSONResponse(
            status_code=422,
            content={
                "detail": {
                    "code": "VALIDATION",
                    "message": "Vérifie les favoris envoyés.",
                }
            },
        )
    return await request_validation_exception_handler(request, exc)


@app.get("/")
async def root():
    return {"name": "Pitchside API", "status": "ok", "docs": "/docs"}


@app.get("/health")
async def health(request: Request):
    cache = getattr(request.app.state, "cache", None)
    return {
        "status": "ok",
        "provider": "football-data.org",
        "cache_entries": await cache.size() if cache else 0,
    }


def _metrics_access_granted(request: Request) -> bool:
    """Vérifie X-Metrics-Token en temps constant. Aucune valeur de jeton n'est journalisée."""
    expected = os.getenv("METRICS_TOKEN", "").strip()
    if not expected:
        return False
    provided = request.headers.get("x-metrics-token", "")
    if not provided:
        return False
    try:
        return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))
    except (TypeError, ValueError):
        return False


@app.get("/metrics")
async def metrics(request: Request):
    """Métriques applicatives, protégées par l'en-tête X-Metrics-Token (METRICS_TOKEN)."""
    if not _metrics_access_granted(request):
        # Réponse identique à une route inexistante : on ne révèle pas l'existence de /metrics.
        logger.debug("metrics access denied path=/metrics")
        raise HTTPException(status_code=404, detail="Not Found")
    data = await request.app.state.metrics.snapshot()
    data["cache_entries"] = await request.app.state.cache.size()
    data["uptime_seconds"] = round(
        time.monotonic() - request.app.state.process_started_monotonic, 1
    ) if hasattr(request.app.state, "process_started_monotonic") else None
    return data


@app.get("/api/competitions")
async def competitions():
    result = []
    for competition in competitions_catalog.enabled_competitions():
        legacy = COMPETITIONS.get(competition.code, {})
        result.append(
            {
                "code": competition.code,
                "id": legacy.get("id"),
                "name": competition.name,
                "country": competition.country,
            }
        )
    return result


STATUS_LABELS = {
    "fr": {
        "SCHEDULED":"À venir", "TIMED":"Programmé", "NOT_STARTED":"À venir", "NS":"À venir",
        "LIVE":"En direct", "IN_PLAY":"En cours", "1H":"En cours", "2H":"En cours",
        "PAUSED":"En pause", "HT":"En pause", "BT":"En pause",
        "FINISHED":"Terminé", "FT":"Terminé", "AET":"Terminé après prolongations", "PEN":"Terminé aux tirs au but",
        "ET":"Prolongations", "P":"Tirs au but",
        "POSTPONED":"Reporté", "PST":"Reporté",
        "SUSPENDED":"Suspendu", "SUSP":"Suspendu",
        "CANCELLED":"Annulé", "CANC":"Annulé",
        "ABANDONED":"Abandonné", "ABD":"Abandonné",
        "INTERRUPTED":"Interrompu", "INT":"Interrompu",
        "AWARDED":"Attribué", "AWD":"Attribué",
        "WALKOVER":"Forfait", "WO":"Forfait",
    },
    "en": {
        "SCHEDULED":"Scheduled", "TIMED":"Scheduled", "NOT_STARTED":"Scheduled", "NS":"Scheduled",
        "LIVE":"Live", "IN_PLAY":"In play", "1H":"In play", "2H":"In play",
        "PAUSED":"Paused", "HT":"Paused", "BT":"Paused",
        "FINISHED":"Finished", "FT":"Full-time", "AET":"After extra time", "PEN":"After penalties",
        "ET":"Extra time", "P":"Penalty shootout",
        "POSTPONED":"Postponed", "PST":"Postponed",
        "SUSPENDED":"Suspended", "SUSP":"Suspended",
        "CANCELLED":"Cancelled", "CANC":"Cancelled",
        "ABANDONED":"Abandoned", "ABD":"Abandoned",
        "INTERRUPTED":"Interrupted", "INT":"Interrupted",
        "AWARDED":"Awarded", "AWD":"Awarded",
        "WALKOVER":"Walkover", "WO":"Walkover",
    },
    "ar": {
        "SCHEDULED":"مجدول", "TIMED":"مجدول", "NOT_STARTED":"مجدول", "NS":"مجدول",
        "LIVE":"مباشر", "IN_PLAY":"جاري", "1H":"جاري", "2H":"جاري",
        "PAUSED":"متوقف مؤقتاً", "HT":"متوقف مؤقتاً", "BT":"متوقف مؤقتاً",
        "FINISHED":"انتهت", "FT":"انتهت", "AET":"انتهى بعد الوقت الإضافي", "PEN":"انتهى بركلات الترجيح",
        "ET":"الوقت الإضافي", "P":"ركلات الترجيح",
        "POSTPONED":"مؤجلة", "PST":"مؤجلة",
        "SUSPENDED":"معلقة", "SUSP":"معلقة",
        "CANCELLED":"ملغاة", "CANC":"ملغاة",
        "ABANDONED":"متوقفة", "ABD":"متوقفة",
        "INTERRUPTED":"متوقفة مؤقتاً", "INT":"متوقفة مؤقتاً",
        "AWARDED":"محسومة", "AWD":"محسومة",
        "WALKOVER":"انسحاب", "WO":"انسحاب",
    },
}

def localized_status_label(status: str, lang: str) -> str:
    labels = STATUS_LABELS.get(lang, STATUS_LABELS["fr"])
    key = (status or "").strip().upper()
    return labels.get(key, status)


def _utc_date_to_timestamp(utc_date: str | None) -> int | None:
    if not utc_date:
        return None
    try:
        dt = datetime.fromisoformat(utc_date.replace("Z", "+00:00"))
        return int(dt.timestamp())
    except ValueError:
        return None


def _safe_logo_url(value: Any) -> str | None:
    """URL de logo fournie par le fournisseur, uniquement si HTTPS absolue valide.

    Retourne l'adresse telle quelle (sans téléchargement, copie, ré-encodage ni proxy),
    ou None si la valeur est absente, non textuelle ou malformée.
    """
    if not isinstance(value, str):
        return None
    candidate = value.strip()
    if not candidate:
        return None
    try:
        parsed = urllib.parse.urlsplit(candidate)
    except ValueError:
        return None
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return None
    return candidate


def _as_dict(value: Any) -> dict[str, Any]:
    """Sous-objet JSON sûr: dict vide si absent ou malformé."""
    return value if isinstance(value, dict) else {}


def _team_id(team: Any) -> int | None:
    """Identifiant numérique d'équipe, None si absent ou malformé."""
    if not isinstance(team, dict):
        return None
    value = team.get("id")
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def normalize_fixture(item: dict[str, Any], lang: str = "fr") -> dict[str, Any]:
    home_team = _as_dict(item.get("homeTeam"))
    away_team = _as_dict(item.get("awayTeam"))
    competition = item.get("competition") or {}
    score = item.get("score") or {}
    full_time = score.get("fullTime") or {}
    status = item.get("status") or "SCHEDULED"
    utc_date = item.get("utcDate")
    league_id = competition.get("id")
    country = competition.get("country") or next(
        (c.get("country") for c in COMPETITIONS.values() if c.get("id") == league_id), None
    )
    return {
        "id": item.get("id"),
        "date": utc_date,
        "timestamp": _utc_date_to_timestamp(utc_date),
        "competition": competition.get("name"),
        "competition_code": competition.get("code"),
        "competition_logo": _safe_logo_url(competition.get("emblem")),
        "league_id": league_id,
        "country": country,
        "round": item.get("matchday"),
        "home_team": home_team.get("name"),
        "away_team": away_team.get("name"),
        "home_logo": _safe_logo_url(home_team.get("crest")),
        "away_logo": _safe_logo_url(away_team.get("crest")),
        "home_team_id": _team_id(home_team),
        "away_team_id": _team_id(away_team),
        "home_score": full_time.get("home"),
        "away_score": full_time.get("away"),
        "status": status,
        "status_label": localized_status_label(status, lang),
        "status_long": None,
        "elapsed": item.get("minute"),
        "venue": item.get("venue"),
    }


def competition_code_for_league(league_id: int | None) -> str | None:
    return next((code for code, item in COMPETITIONS.items() if item["id"] == league_id), None)


def _legacy_league_id(code: str | None) -> int | None:
    if not code:
        return None
    entry = COMPETITIONS.get(code)
    return entry["id"] if entry else None


def _provider_match_id(provider_id: Any) -> int | str | None:
    """Convertit provider_id en int si numérique, sinon conserve la valeur brute."""
    if isinstance(provider_id, bool):
        return None
    if isinstance(provider_id, int):
        return provider_id
    if isinstance(provider_id, str):
        candidate = provider_id.strip()
        if not candidate:
            return None
        if candidate.isdigit():
            try:
                return int(candidate)
            except ValueError:
                pass
        return provider_id
    return None


LIVE_STATUSES = frozenset(
    {"LIVE", "IN_PLAY", "PAUSED", "1H", "2H", "HT", "BT", "ET", "P"}
)


def _normalize_provider_match(match: ProviderMatch, lang: str = "fr") -> dict[str, Any]:
    competition = competitions_catalog.get_competition(match.competition_code)
    status = (match.status or "").strip().upper() or "SCHEDULED"
    utc_date = match.utc_date
    return {
        "id": _provider_match_id(match.provider_id),
        "date": utc_date,
        "timestamp": _utc_date_to_timestamp(utc_date),
        "competition": competition.name if competition else None,
        "competition_code": match.competition_code,
        "competition_logo": _safe_logo_url(match.competition_logo),
        "league_id": _legacy_league_id(match.competition_code),
        "country": competition.country if competition else None,
        "round": match.matchday,
        "home_team": match.home_name,
        "away_team": match.away_name,
        "home_logo": _safe_logo_url(match.home_logo),
        "away_logo": _safe_logo_url(match.away_logo),
        "home_team_id": match.home_team_id,
        "away_team_id": match.away_team_id,
        "home_score": match.home_score,
        "away_score": match.away_score,
        "status": status,
        "status_label": localized_status_label(status, lang),
        "status_long": None,
        "elapsed": match.minute,
        "venue": match.venue,
    }


@app.get("/api/scores")
async def scores(
    request: Request,
    response: Response,
    lang: str = Query("fr", pattern="^(fr|en|ar)$"),
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    live: bool = Query(False),
    league: int | None = Query(None, ge=1),
    season: int | None = Query(None, ge=2000, le=2100),
):
    """Scores et rencontres; compatible avec /api/scores?lang=fr."""
    today = datetime.now(CASABLANCA_TZ).date()
    start = date_from or today
    end = date_to or start
    if end < start:
        raise HTTPException(status_code=400, detail="La date 'to' doit être postérieure ou égale à 'from'.")
    if (end - start).days > 7:
        raise HTTPException(status_code=400, detail="La période demandée ne peut pas dépasser 7 jours.")

    # Une requête live ne doit jamais partager l'entrée de cache d'une requête normale.
    live_suffix = "live" if live else "all"

    if league is not None:
        competition_code = competition_code_for_league(league)
        if competition_code is None:
            raise HTTPException(status_code=404, detail="Compétition inconnue.")
        codes_actives = [competition_code]
        cache_key = f"matches:{league}:{start}:{end}:{live_suffix}"
    else:
        codes_actives = [
            competition.code
            for competition in competitions_catalog.enabled_competitions()
        ]
        cache_key = f"matches:all:{start}:{end}:{live_suffix}"

    provider: FootballDataProvider = request.app.state.provider

    async def fetch_matches() -> list[ProviderMatch]:
        return await provider.get_matches(codes_actives, start, end)

    matches, updated_at, is_stale = await cached_provider_call(
        request, cache_key, FIXTURES_TTL, fetch_matches
    )
    rows = []
    for match in matches:
        row = _normalize_provider_match(match, lang)
        if live and row["status"] not in LIVE_STATUSES:
            continue
        rows.append(row)
    rows.sort(key=lambda row: row.get("timestamp") or 0)
    response.headers["X-Pitchside-Cache"] = "stale" if is_stale else "fresh-or-hit"
    response.headers["X-Pitchside-Updated-At"] = updated_at
    has_live = any(row.get("status") in LIVE_STATUSES for row in rows)
    response.headers["X-Pitchside-Poll-After"] = "30" if has_live else "600"
    return rows



def current_season(now: datetime | date | None = None) -> int:
    """Saison football en cours: nouvelle saison à partir de juillet."""
    if now is None:
        now = datetime.now(timezone.utc)
    return now.year if now.month >= 7 else now.year - 1


@app.get("/api/standings/{comp}")
async def standings(
    request: Request,
    response: Response,
    comp: str,
    season: int | None = Query(default=None, ge=2000, le=2100),
):
    competition = competitions_catalog.get_competition(comp)
    if competition is None:
        raise HTTPException(status_code=404, detail="Compétition inconnue.")
    code = competition.code

    # Le forfait gratuit football-data.org permet les saisons récentes.
    if season is None:
        today = datetime.now(CASABLANCA_TZ).date()
        season = competitions_catalog.season_for(code, today)

    cache_key = f"standings:{code}:{season}"
    provider: FootballDataProvider = request.app.state.provider

    async def fetch_standings() -> ProviderStandings:
        return await provider.get_standings(code, season)

    standings_data, updated_at, is_stale = await cached_provider_call(
        request,
        cache_key,
        STANDINGS_TTL,
        fetch_standings,
    )

    response.headers["X-Pitchside-Cache"] = (
        "stale" if is_stale else "fresh-or-hit"
    )

    competition_logo = _safe_logo_url(standings_data.competition_logo)

    if not standings_data.rows:
        return {
            "season": season,
            "competition_logo": competition_logo,
            "standings": [],
            "updated_at": updated_at,
            "stale": is_stale,
        }

    rows = []
    for item in standings_data.rows:
        rows.append({
            "position": item.position,
            "team": item.team_name,
            "team_logo": _safe_logo_url(item.team_logo),
            "team_id": item.team_id,
            "played": item.played,
            "won": item.won,
            "draw": item.draw,
            "lost": item.lost,
            "goals_for": item.goals_for,
            "goals_against": item.goals_against,
            "goal_diff": item.goal_difference,
            "points": item.points,
            "form": item.form,
            "description": item.description,
        })

    return {
        "season": season,
        "competition_logo": competition_logo,
        "standings": rows,
        "updated_at": updated_at,
        "stale": is_stale,
    }


@app.get("/api/fixtures/{fixture_id}")
async def fixture_detail(request: Request, response: Response, fixture_id: int, lang: str = Query("fr", pattern="^(fr|en|ar)$")):
    if fixture_id <= 0:
        raise HTTPException(status_code=400, detail="Identifiant de match invalide.")
    payload, is_stale = await cached_api_call(
        request, f"matches:id:{fixture_id}", FIXTURES_TTL, f"/matches/{fixture_id}", None
    )
    response.headers["X-Pitchside-Cache"] = "stale" if is_stale else "fresh-or-hit"
    if not payload or not payload.get("id"):
        raise HTTPException(status_code=404, detail="Match introuvable.")
    return normalize_fixture(payload, lang)


@app.get("/api/provider/status")
async def provider_status(request: Request):
    """Diagnostic léger; ne révèle jamais la clé API."""
    return {
        "provider": "football-data.org",
        "configured": bool(API_KEY),
        "base_url": API_BASE_URL,
        "cache_entries": await request.app.state.cache.size(),
    }


# L'horloge de démarrage est initialisée à l'import pour les métriques de processus.
app.state.process_started_monotonic = time.monotonic()
