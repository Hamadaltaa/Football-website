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
import inspect
import logging
import math
import os
import time
import urllib.parse
from collections.abc import Awaitable, Callable, Iterable
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, AsyncIterator
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI, HTTPException, Path, Query, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders

import auth
import cache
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
from provider.football_data import FootballDataProvider, split_shootout_score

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

# Cache des réponses normalisées : durées adaptatives, stale-while-revalidate et backoff.
SCORES_WINDOW_PRE_MINUTES = 10
SCORES_WINDOW_POST_MINUTES = 150
SCORES_TTL_ACTIVE = 60
SCORES_TTL_ALL_FINISHED = 1800
SCORES_TTL_MIN = 60
SCORES_TTL_MAX = 3600
SCORES_TTL_FALLBACK = 3600
STANDINGS_TTL_ACTIVE = 300
STANDINGS_TTL_IDLE = 21600
STANDINGS_TTL_NO_DATA = 1800
CACHE_STALE_TTL_ADAPTIVE = 86400
BACKOFF_FIRST_SECONDS = 30
BACKOFF_MAX_SECONDS = 300
POLL_AFTER_MIN = 15
POLL_AFTER_STALE_MARGIN = 5
LATE_MATCH_CHECK_MIN_SECONDS = 150 * 60
LATE_MATCH_CHECK_MAX_SECONDS = 48 * 60 * 60
LATE_MATCH_CHECK_TIMEOUT_SECONDS = 8
LATE_MATCH_CHECK_MAX_CALLS = 3
LATE_MATCH_CACHE_KEY_PREFIX = "late-match:"
LATE_MATCH_CACHE_STALE_TTL = 0.0
LATE_MATCH_CACHE_TTL_FINISHED = 86400
LATE_MATCH_CACHE_TTL_PENDING = 600
LATE_MATCH_PENDING_STATUSES = frozenset({"SCHEDULED", "TIMED"})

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
    legacy_cache: TTLCache = request.app.state.legacy_cache
    cached = await legacy_cache.get(key)
    if cached is not None:
        await request.app.state.metrics.increment("cache_hits")
        return cached, False
    await request.app.state.metrics.increment("cache_misses")
    api: FootballDataClient = request.app.state.api
    try:
        payload = await api.get(endpoint, params)
    except HTTPException:
        stale = await legacy_cache.get_stale(key)
        if stale is None:
            raise
        await request.app.state.metrics.increment("stale_fallbacks")
        logger.warning("Serving stale cache after provider failure key=%s", key)
        return stale, True
    await legacy_cache.set(key, payload, ttl)
    await request.app.state.metrics.increment("upstream_success")
    return payload, False


def _provider_http_error(exc: ProviderError) -> HTTPException:
    """Traduit les erreurs du provider en statuts/messages français du contrat public."""
    if type(exc) is ProviderError and "(HTTP 404)" in str(exc):
        return HTTPException(status_code=404, detail="Ressource introuvable.")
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


async def purge_loop(
    cache: TTLCache,
    interval: int,
    max_failures: int = PURGE_MAX_FAILURES,
    legacy_cache: TTLCache | None = None,
) -> None:
    """Purge périodique; erreurs journalisées, retries bornés, annulation propagée."""
    failures = 0
    while True:
        try:
            await asyncio.sleep(interval)
            removed = await cache.purge_expired()
            if legacy_cache is not None:
                removed += await legacy_cache.purge_expired()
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


async def _wait_for_background_tasks(tasks: list[asyncio.Task[Any]]) -> None:
    pending = {task for task in tasks if not task.done()}
    if pending:
        await asyncio.wait(pending)


async def _close_resources_after_tasks(
    tasks: list[asyncio.Task[Any]], resources: AsyncExitStack, app: FastAPI | None = None
) -> None:
    """Attend la fin de toutes les tâches restantes avant de fermer les ressources."""
    pending = [task for task in tasks if not task.done()]
    if not pending:
        await resources.aclose()
        if app is not None:
            app.state.unclosed_resources = None
            app.state.deferred_cleanup_task = None
        logger.info("Ressources différées fermées après la fin du worker")
        return
    waiter = asyncio.create_task(
        _wait_for_background_tasks(pending),
        name="pitchside-background-tasks-wait",
    )
    await _close_resources_after_task(waiter, resources, app)


async def _dispose_db_engine() -> None:
    try:
        db.dispose_engine()
    except Exception:
        logger.exception("Échec de la libération du moteur de base de données")


async def _cache_entry_count(cache_store: Any) -> int:
    """Nombre d'entrées du cache, compatible CacheStore et TTLCache legacy."""
    if cache_store is None:
        return 0
    size = getattr(cache_store, "size", None)
    if callable(size):
        try:
            result = size()
            if inspect.isawaitable(result):
                result = await result
            return int(result)
        except Exception:
            pass
    entries = getattr(cache_store, "_entries", None)
    if isinstance(entries, dict):
        return len(entries)
    for attr in ("fallback", "primary"):
        nested = getattr(cache_store, attr, None)
        if nested is not None:
            count = await _cache_entry_count(nested)
            if count:
                return count
    return 0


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

        cache_store = cache.create_cache_store()
        resources.push_async_callback(cache_store.aclose)
        legacy_cache = TTLCache()
        limiter = APIRequestLimiter(API_MIN_INTERVAL)
        app.state.http_client = http_client
        app.state.cache = cache_store
        app.state.legacy_cache = legacy_cache
        app.state.api = FootballDataClient(http_client, limiter)
        app.state.failure_counts = {}
        app.state.last_provider_errors = {}
        app.state.matches_snapshot = {}
        app.state.revalidate_tasks = set()

        provider = FootballDataProvider(
            base_url=API_BASE_URL,
            api_key=API_KEY,
            min_interval=API_MIN_INTERVAL,
            timeout=REQUEST_TIMEOUT,
        )
        resources.push_async_callback(provider.aclose)
        app.state.provider = provider

        purge_task = asyncio.create_task(
            purge_loop(
                cache_store,
                CACHE_PURGE_INTERVAL,
                legacy_cache=legacy_cache,
            ),
            name="pitchside-cache-purge",
        )
        app.state.purge_task = purge_task
        purge_task.add_done_callback(lambda completed: _log_purge_task_result(completed, app))

        app.state.prewarm_task = None
        if _prewarm_enabled():
            prewarm_task = asyncio.create_task(_prewarm(app), name="pitchside-prewarm")
            app.state.prewarm_task = prewarm_task
            prewarm_task.add_done_callback(
                lambda completed: _log_prewarm_task_result(completed, app)
            )

        yield
    finally:
        app.state.shutting_down = True
        background_tasks: list[asyncio.Task[Any]] = []
        prewarm_task_ref = getattr(app.state, "prewarm_task", None)
        if prewarm_task_ref is not None:
            background_tasks.append(prewarm_task_ref)
        revalidate_tasks = getattr(app.state, "revalidate_tasks", None)
        if revalidate_tasks:
            background_tasks.extend(list(revalidate_tasks))
        task = getattr(app.state, "purge_task", None)
        if task is not None:
            background_tasks.append(task)

        if not background_tasks:
            await resources.aclose()
        else:
            # Annulation groupée puis un seul délai global borné pour toutes les tâches.
            for background_task in background_tasks:
                background_task.cancel()
            try:
                await asyncio.wait(
                    set(background_tasks),
                    timeout=BACKGROUND_STOP_TIMEOUT,
                )
            except asyncio.CancelledError:
                remaining = [t for t in background_tasks if not t.done()]
                cleanup = asyncio.create_task(
                    _close_resources_after_tasks(remaining, resources, app),
                    name="pitchside-deferred-resource-cleanup",
                )
                cleanup.add_done_callback(_log_cleanup_task_result)
                app.state.deferred_cleanup_task = cleanup
                app.state.unclosed_resources = resources
                raise

            # Consomme les résultats des tâches terminées (sans détail sensible).
            for background_task in background_tasks:
                if not background_task.done():
                    continue
                try:
                    background_task.result()
                except asyncio.CancelledError:
                    pass
                except Exception as exc:
                    logger.error(
                        "Une tâche de fond s'est terminée avec une erreur (%s)",
                        type(exc).__name__,
                    )

            # Laisse les callbacks done s'exécuter (ex. suppression de revalidate_tasks).
            await asyncio.sleep(0)
            if isinstance(revalidate_tasks, set):
                for background_task in background_tasks:
                    if background_task.done():
                        revalidate_tasks.discard(background_task)

            remaining = [t for t in background_tasks if not t.done()]
            if not remaining:
                await resources.aclose()
            else:
                logger.critical(
                    "Arrêt: %s tâche(s) de fond n'ont pas répondu à l'annulation après %.1fs; "
                    "ressources maintenues ouvertes.",
                    len(remaining),
                    BACKGROUND_STOP_TIMEOUT,
                )
                cleanup = asyncio.create_task(
                    _close_resources_after_tasks(remaining, resources, app),
                    name="pitchside-deferred-resource-cleanup",
                )
                cleanup.add_done_callback(_log_cleanup_task_result)
                app.state.deferred_cleanup_task = cleanup
                app.state.unclosed_resources = resources
                logger.critical("Nettoyage différé programmé; ressources maintenues ouvertes jusqu'à la fin du worker.")


MAX_REQUEST_BODY_BYTES = 65536


def _is_no_store_path(path: str) -> bool:
    return (
        path.startswith("/api/auth/")
        or path == "/api/favorites"
        or path.startswith("/api/favorites/")
    )


def _parse_content_length(scope: dict[str, Any]) -> int | None:
    for raw_name, raw_value in scope.get("headers", ()):
        if isinstance(raw_name, bytes):
            name = raw_name.lower()
        else:
            name = str(raw_name).lower().encode("latin-1")
        if name != b"content-length":
            continue
        try:
            value = (
                raw_value.decode("ascii")
                if isinstance(raw_value, bytes)
                else str(raw_value)
            )
            text = value.strip()
            if not text or not text.isdigit():
                return None
            return int(text)
        except (UnicodeDecodeError, ValueError):
            return None
    return None


async def _send_payload_too_large(scope: dict[str, Any], receive: Any, send: Any) -> None:
    response = JSONResponse(
        status_code=413,
        content={
            "detail": {
                "code": "PAYLOAD_TOO_LARGE",
                "message": "Le corps de la requête est trop volumineux.",
            }
        },
    )
    await response(scope, receive, send)


class SecurityHeadersMiddleware:
    """Ajoute les en-têtes de sécurité à toutes les réponses HTTP."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")

        async def send_with_headers(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                headers["X-Frame-Options"] = "DENY"
                if _is_no_store_path(path):
                    headers["Cache-Control"] = "no-store"
                if APP_ENV == "production":
                    headers["Strict-Transport-Security"] = "max-age=31536000"
                    headers["Content-Security-Policy"] = (
                        "default-src 'none'; frame-ancestors 'none'"
                    )
            await send(message)

        await self.app(scope, receive, send_with_headers)


class RequestBodyLimitMiddleware:
    """Limite la taille du corps des requêtes HTTP à max_bytes octets."""

    def __init__(self, app: Any, max_bytes: int = MAX_REQUEST_BODY_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        content_length = _parse_content_length(scope)
        if content_length is not None and content_length > self.max_bytes:
            await _send_payload_too_large(scope, receive, send)
            return

        chunks: list[bytes] = []
        total = 0
        buffered_messages: list[dict[str, Any]] = []
        while True:
            message = await receive()
            message_type = message.get("type")
            if message_type == "http.request":
                chunk = message.get("body", b"") or b""
                total += len(chunk)
                if total > self.max_bytes:
                    await _send_payload_too_large(scope, receive, send)
                    return
                chunks.append(chunk)
                if not message.get("more_body", False):
                    break
            else:
                buffered_messages.append(message)
                break

        body = b"".join(chunks)
        sent_body = False

        async def replay_receive() -> dict[str, Any]:
            nonlocal sent_body
            if not sent_body:
                sent_body = True
                return {"type": "http.request", "body": body, "more_body": False}
            if buffered_messages:
                return buffered_messages.pop(0)
            return await receive()

        await self.app(scope, replay_receive, send)


app = FastAPI(
    title="Pitchside API",
    description="API football pour le site Pitchside — données fournies par football-data.org v4.",
    version="1.2.0",
    lifespan=lifespan,
    docs_url="/docs" if APP_ENV in {"development", "test"} else None,
    redoc_url="/redoc" if APP_ENV in {"development", "test"} else None,
    openapi_url="/openapi.json" if APP_ENV in {"development", "test"} else None,
)

# Ordre d'enregistrement (Starlette : le dernier ajouté est le plus externe) :
# limite du corps -> CORS -> logging -> en-têtes de sécurité.
app.add_middleware(RequestBodyLimitMiddleware, max_bytes=MAX_REQUEST_BODY_BYTES)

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


app.add_middleware(SecurityHeadersMiddleware)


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
    cache_store = getattr(request.app.state, "cache", None)
    return {
        "status": "ok",
        "provider": "football-data.org",
        "cache_entries": await _cache_entry_count(cache_store),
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
    data["cache_entries"] = await _cache_entry_count(request.app.state.cache)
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


FINISHED_STATUSES = frozenset(
    {
        "FINISHED",
        "FT",
        "AET",
        "PEN",
        "AWARDED",
        "AWD",
        "WALKOVER",
        "WO",
        "CANCELLED",
        "CANC",
        "ABANDONED",
        "ABD",
    }
)


def _to_utc_datetime(value: Any) -> datetime | None:
    """Convertit datetime aware/naive (UTC), timestamp numérique ou ISO en UTC."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        normalized = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
        try:
            parsed = datetime.fromisoformat(normalized)
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    return None


def _match_kickoff(match: Any) -> datetime | None:
    if isinstance(match, dict):
        for key in ("date", "utcDate", "utc_date"):
            value = match.get(key)
            if value is not None:
                kickoff = _to_utc_datetime(value)
                if kickoff is not None:
                    return kickoff
        if match.get("timestamp") is not None:
            kickoff = _to_utc_datetime(match.get("timestamp"))
            if kickoff is not None:
                return kickoff
        return None
    for attr in ("utc_date", "date"):
        value = getattr(match, attr, None)
        if value is not None:
            kickoff = _to_utc_datetime(value)
            if kickoff is not None:
                return kickoff
    timestamp = getattr(match, "timestamp", None)
    if timestamp is not None:
        return _to_utc_datetime(timestamp)
    return None


def _match_status(match: Any) -> str:
    if isinstance(match, dict):
        status = match.get("status")
    else:
        status = getattr(match, "status", None)
    if not isinstance(status, str):
        return ""
    return status.strip().upper()


def _match_competition_code(match: Any) -> str | None:
    if isinstance(match, dict):
        code = match.get("competition_code")
    else:
        code = getattr(match, "competition_code", None)
    if not isinstance(code, str):
        return None
    normalized = code.strip().upper()
    return normalized or None


def _active_windows(
    matches: Any,
    competition_code: str | None = None,
) -> dict[date, tuple[datetime, datetime, bool]]:
    """Fenêtres actives par jour UTC: (ouverture, fermeture, tous_termines)."""
    if matches is None:
        return {}
    filter_code = None
    if isinstance(competition_code, str) and competition_code.strip():
        filter_code = competition_code.strip().upper()

    grouped: dict[date, dict[str, Any]] = {}
    for match in matches:
        if filter_code is not None:
            if _match_competition_code(match) != filter_code:
                continue
        kickoff = _match_kickoff(match)
        if kickoff is None:
            continue
        day = kickoff.date()
        finished = _match_status(match) in FINISHED_STATUSES
        info = grouped.get(day)
        if info is None:
            grouped[day] = {
                "first": kickoff,
                "last": kickoff,
                "all_finished": finished,
            }
        else:
            if kickoff < info["first"]:
                info["first"] = kickoff
            if kickoff > info["last"]:
                info["last"] = kickoff
            if not finished:
                info["all_finished"] = False

    pre = timedelta(minutes=SCORES_WINDOW_PRE_MINUTES)
    post = timedelta(minutes=SCORES_WINDOW_POST_MINUTES)
    return {
        day: (
            info["first"] - pre,
            info["last"] + post,
            bool(info["all_finished"]),
        )
        for day, info in grouped.items()
    }


def compute_scores_ttl(matches: Any, now: Any) -> int:
    """Durée de cache adaptative de /api/scores (fonction pure)."""
    now_dt = _to_utc_datetime(now)
    if now_dt is None:
        return SCORES_TTL_FALLBACK
    try:
        windows = _active_windows(matches)
    except TypeError:
        return SCORES_TTL_FALLBACK
    if not windows:
        return SCORES_TTL_FALLBACK

    active = [
        all_finished
        for start, end, all_finished in windows.values()
        if start <= now_dt <= end
    ]
    if active:
        return SCORES_TTL_ACTIVE if any(not finished for finished in active) else SCORES_TTL_ALL_FINISHED

    next_opens = [
        start for start, _end, _all_finished in windows.values() if start > now_dt
    ]
    if not next_opens:
        return SCORES_TTL_FALLBACK
    remaining = (min(next_opens) - now_dt).total_seconds()
    ttl = math.ceil(remaining)
    return int(min(SCORES_TTL_MAX, max(SCORES_TTL_MIN, ttl)))


def compute_standings_ttl(code: str, matches: Any, now: Any) -> int:
    """Durée de cache adaptative de /api/standings (fonction pure)."""
    if matches is None:
        return STANDINGS_TTL_NO_DATA
    try:
        match_list = list(matches)
    except TypeError:
        return STANDINGS_TTL_NO_DATA
    if not match_list:
        return STANDINGS_TTL_NO_DATA
    if not isinstance(code, str) or not code.strip():
        return STANDINGS_TTL_IDLE
    now_dt = _to_utc_datetime(now)
    if now_dt is None:
        return STANDINGS_TTL_IDLE
    windows = _active_windows(match_list, competition_code=code)
    for start, end, _all_finished in windows.values():
        if start <= now_dt <= end:
            return STANDINGS_TTL_ACTIVE
    return STANDINGS_TTL_IDLE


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
    score = item.get("score")
    home_score, away_score, home_penalties, away_penalties = split_shootout_score(score)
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
        "home_score": home_score,
        "away_score": away_score,
        "home_penalties": home_penalties,
        "away_penalties": away_penalties,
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
        "home_penalties": match.home_penalties,
        "away_penalties": match.away_penalties,
        "status": status,
        "status_label": localized_status_label(status, lang),
        "status_long": None,
        "elapsed": match.minute,
        "venue": match.venue,
    }


def _normalize_provider_standings(
    standings_data: ProviderStandings, season: int
) -> dict[str, Any]:
    competition_logo = _safe_logo_url(standings_data.competition_logo)
    rows = []
    for item in standings_data.rows:
        rows.append(
            {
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
            }
        )
    return {
        "season": season,
        "competition_logo": competition_logo,
        "standings": rows,
    }


async def _apply_provider_failure(app: FastAPI, key: str, exc: ProviderError) -> HTTPException:
    """Mémorise l'erreur traduite et arme un backoff exponentiel borné."""
    translated = _provider_http_error(exc)
    counts = getattr(app.state, "failure_counts", None)
    if counts is None:
        counts = {}
        app.state.failure_counts = counts
    count = counts.get(key, 0) + 1
    counts[key] = count
    delay = min(
        BACKOFF_FIRST_SECONDS * (2 ** (count - 1)),
        BACKOFF_MAX_SECONDS,
    )
    errors = getattr(app.state, "last_provider_errors", None)
    if errors is None:
        errors = {}
        app.state.last_provider_errors = errors
    errors[key] = (translated.status_code, translated.detail)
    await app.state.cache.set_backoff(key, delay)
    return translated


async def _clear_provider_failure(app: FastAPI, key: str) -> None:
    counts = getattr(app.state, "failure_counts", None)
    if counts is not None:
        counts.pop(key, None)
    errors = getattr(app.state, "last_provider_errors", None)
    if errors is not None:
        errors.pop(key, None)
    await app.state.cache.set_backoff(key, 0)


def _remembered_provider_error(app: FastAPI, key: str) -> HTTPException:
    errors = getattr(app.state, "last_provider_errors", None) or {}
    remembered = errors.get(key)
    if remembered is None:
        return HTTPException(status_code=502, detail="Erreur du fournisseur football.")
    status_code, detail = remembered
    return HTTPException(status_code=status_code, detail=detail)


async def _revalidate_cache_key(
    app: FastAPI,
    key: str,
    fetch_and_prepare: Callable[[], Awaitable[tuple[Any, int]]],
) -> None:
    cache_store = app.state.cache
    metrics = app.state.metrics
    lock = cache_store.lock(key)
    async with lock:
        entry = await cache_store.get(key)
        if entry is not None and entry.is_fresh():
            return
        if await cache_store.get_backoff(key) is not None:
            return
        try:
            value, ttl = await fetch_and_prepare()
        except asyncio.CancelledError:
            raise
        except ProviderError as exc:
            await _apply_provider_failure(app, key, exc)
            logger.warning(
                "Revalidation en arrière-plan: échec fournisseur (%s)",
                type(exc).__name__,
            )
            return
        except Exception as exc:
            logger.warning(
                "Revalidation en arrière-plan échouée (%s)",
                type(exc).__name__,
            )
            return
        await cache_store.set(
            key,
            value,
            ttl,
            stale_ttl=CACHE_STALE_TTL_ADAPTIVE,
        )
        await metrics.increment("upstream_success")
        await _clear_provider_failure(app, key)


async def _maybe_schedule_revalidation(
    app: FastAPI,
    key: str,
    fetch_and_prepare: Callable[[], Awaitable[tuple[Any, int]]],
) -> None:
    if getattr(app.state, "shutting_down", False):
        return
    cache_store = app.state.cache
    if await cache_store.get_backoff(key) is not None:
        return
    if cache_store.lock(key).locked():
        return
    tasks = getattr(app.state, "revalidate_tasks", None)
    if tasks is None:
        tasks = set()
        app.state.revalidate_tasks = tasks
    task_name = f"pitchside-cache-revalidate:{key}"
    for existing in tasks:
        if not existing.done() and existing.get_name() == task_name:
            return
    # Revérification synchrone juste avant la création : aucun await entre les deux.
    if getattr(app.state, "shutting_down", False):
        return
    task = asyncio.create_task(
        _revalidate_cache_key(app, key, fetch_and_prepare),
        name=task_name,
    )
    tasks.add(task)

    def _done(completed: asyncio.Task[Any]) -> None:
        tasks.discard(completed)
        if completed.cancelled():
            if getattr(app.state, "shutting_down", False):
                logger.info("Revalidation en arrière-plan annulée pendant l'arrêt")
            else:
                logger.warning("Revalidation en arrière-plan annulée prématurément")
            return
        error = completed.exception()
        if error is not None:
            logger.error(
                "Revalidation en arrière-plan terminée en erreur (%s)",
                type(error).__name__,
            )

    task.add_done_callback(_done)


async def _resolve_cached_entry(
    app: FastAPI,
    key: str,
    fetch_and_prepare: Callable[[], Awaitable[tuple[Any, int]]],
) -> tuple[cache.CacheEntry, bool]:
    """Retourne (entrée de cache servie, stale) selon fraîcheur/SWR/backoff."""
    cache_store = app.state.cache
    metrics = app.state.metrics

    entry = await cache_store.get(key)
    if entry is not None:
        if entry.is_fresh():
            await metrics.increment("cache_hits")
            return entry, False
        await metrics.increment("cache_hits")
        await _maybe_schedule_revalidation(app, key, fetch_and_prepare)
        return entry, True

    lock = cache_store.lock(key)
    result_entry: cache.CacheEntry | None = None
    result_stale = False
    schedule_after_lock = False
    async with lock:
        entry = await cache_store.get(key)
        if entry is not None:
            if entry.is_fresh():
                await metrics.increment("cache_hits")
                result_entry, result_stale = entry, False
            else:
                await metrics.increment("cache_hits")
                result_entry, result_stale = entry, True
                schedule_after_lock = True
        else:
            await metrics.increment("cache_misses")
            backoff = await cache_store.get_backoff(key)
            if backoff is not None:
                raise _remembered_provider_error(app, key)
            try:
                value, ttl = await fetch_and_prepare()
            except ProviderError as exc:
                translated = await _apply_provider_failure(app, key, exc)
                stale_entry = await cache_store.get(key)
                if stale_entry is not None and not stale_entry.is_fresh():
                    await metrics.increment("stale_fallbacks")
                    logger.warning("Serving stale cache after provider failure")
                    result_entry, result_stale = stale_entry, True
                elif stale_entry is not None:
                    result_entry, result_stale = stale_entry, False
                else:
                    raise translated from exc
            else:
                await cache_store.set(
                    key,
                    value,
                    ttl,
                    stale_ttl=CACHE_STALE_TTL_ADAPTIVE,
                )
                await metrics.increment("upstream_success")
                await _clear_provider_failure(app, key)
                stored_entry = await cache_store.get(key)
                if stored_entry is None:
                    stored_at = time.time()
                    stored_entry = cache.CacheEntry(
                        value=value,
                        stored_at=stored_at,
                        expires_at=stored_at + ttl,
                        stale_until=stored_at + ttl + CACHE_STALE_TTL_ADAPTIVE,
                    )
                result_entry, result_stale = stored_entry, False

    if schedule_after_lock and result_stale:
        await _maybe_schedule_revalidation(app, key, fetch_and_prepare)
    assert result_entry is not None
    return result_entry, result_stale


def _entry_updated_at_iso(entry: cache.CacheEntry) -> str:
    return datetime.fromtimestamp(entry.stored_at, tz=timezone.utc).isoformat()


def _poll_after_value(entry: cache.CacheEntry, stale: bool) -> str:
    remaining = math.ceil(entry.expires_at - time.time())
    seconds = max(POLL_AFTER_MIN, remaining)
    if stale:
        seconds += POLL_AFTER_STALE_MARGIN
    return str(int(seconds))


def _apply_cache_headers(response: Response, entry: cache.CacheEntry, stale: bool) -> None:
    response.headers["X-Pitchside-Cache"] = "stale" if stale else "fresh-or-hit"
    response.headers["X-Pitchside-Updated-At"] = _entry_updated_at_iso(entry)
    response.headers["X-Pitchside-Poll-After"] = _poll_after_value(entry, stale)


async def _refresh_late_matches(
    app: FastAPI,
    provider: Any,
    rows: list[dict[str, Any]],
) -> bool:
    """Revérifie un par un les matchs anciens potentiellement en retard côté fournisseur.

    Retourne True si au moins un candidat n'a pas pu être vérifié (quota ou
    erreur fournisseur) ou s'il reste non terminé après vérification.
    """
    get_match = getattr(provider, "get_match", None)
    if not callable(get_match):
        return False

    now = time.time()
    candidates: list[tuple[int, float, Any]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        status = row.get("status")
        if status not in LATE_MATCH_PENDING_STATUSES and status not in LIVE_STATUSES:
            continue
        kickoff = row.get("timestamp")
        if not isinstance(kickoff, (int, float)) or isinstance(kickoff, bool):
            continue
        age = now - kickoff
        if age < LATE_MATCH_CHECK_MIN_SECONDS or age > LATE_MATCH_CHECK_MAX_SECONDS:
            continue
        match_id = row.get("id")
        if match_id is None:
            continue
        candidates.append((index, float(kickoff), match_id))
    candidates.sort(key=lambda item: item[1], reverse=True)

    cache_store = app.state.cache
    provider_calls = 0
    pending = False
    for index, _kickoff, match_id in candidates:
        cache_key = f"{LATE_MATCH_CACHE_KEY_PREFIX}{match_id}"
        entry = await cache_store.get(cache_key)
        if entry is not None and entry.is_fresh():
            payload = entry.value if isinstance(entry.value, dict) else None
            if payload is not None and "row" in payload:
                cached_row = payload["row"]
                if isinstance(cached_row, dict):
                    rows[index] = dict(cached_row)
                    if cached_row.get("status") not in FINISHED_STATUSES:
                        pending = True
                    continue
            pending = True
        if provider_calls >= LATE_MATCH_CHECK_MAX_CALLS:
            pending = True
            continue
        provider_calls += 1
        try:
            fresh_match = await asyncio.wait_for(
                get_match(match_id), LATE_MATCH_CHECK_TIMEOUT_SECONDS
            )
        except (ProviderError, asyncio.TimeoutError) as exc:
            logger.warning(
                "Late match refresh stopped (match_id=%s, %s)",
                match_id,
                type(exc).__name__,
            )
            provider_calls = LATE_MATCH_CHECK_MAX_CALLS
            pending = True
            continue
        updated: dict[str, Any] | None = None
        if fresh_match is not None:
            updated = _normalize_provider_match(fresh_match)
            rows[index] = updated
        status = updated.get("status") if updated is not None else None
        if status not in FINISHED_STATUSES:
            pending = True
        ttl = (
            LATE_MATCH_CACHE_TTL_FINISHED
            if status in FINISHED_STATUSES
            else LATE_MATCH_CACHE_TTL_PENDING
        )
        await cache_store.set(
            cache_key,
            {"row": updated},
            ttl,
            stale_ttl=LATE_MATCH_CACHE_STALE_TTL,
        )
    return pending


async def _load_scores(
    app: FastAPI,
    *,
    league_id: int | None,
    start: date,
    end: date,
    live: bool,
    lang: str,
) -> tuple[list[dict[str, Any]], cache.CacheEntry, bool]:
    live_suffix = "live" if live else "all"
    if league_id is not None:
        competition_code = competition_code_for_league(league_id)
        if competition_code is None:
            raise HTTPException(status_code=404, detail="Compétition inconnue.")
        codes_actives = [competition_code]
        cache_key = f"matches:{league_id}:{start}:{end}:{live_suffix}"
    else:
        codes_actives = [
            competition.code
            for competition in competitions_catalog.enabled_competitions()
        ]
        cache_key = f"matches:all:{start}:{end}:{live_suffix}"

    provider: FootballDataProvider = app.state.provider

    async def fetch_and_prepare() -> tuple[list[dict[str, Any]], int]:
        matches = await provider.get_matches(codes_actives, start, end)
        normalized = [_normalize_provider_match(match) for match in matches]
        pending = await _refresh_late_matches(app, provider, normalized)
        normalized.sort(key=lambda row: row.get("timestamp") or 0)
        now_dt = datetime.fromtimestamp(time.time(), tz=timezone.utc)
        ttl = compute_scores_ttl(normalized, now_dt)
        if pending:
            ttl = min(ttl, LATE_MATCH_CACHE_TTL_PENDING)
        if live:
            selected = [
                row for row in normalized if row.get("status") in LIVE_STATUSES
            ]
        else:
            selected = list(normalized)
        selected.sort(key=lambda row: row.get("timestamp") or 0)
        value = [dict(row) for row in selected]
        return value, ttl

    entry, is_stale = await _resolve_cached_entry(app, cache_key, fetch_and_prepare)
    raw_rows = entry.value if isinstance(entry.value, list) else []
    rows: list[dict[str, Any]] = []
    for row in raw_rows:
        if not isinstance(row, dict):
            continue
        copied = dict(row)
        copied["status_label"] = localized_status_label(
            copied.get("status") or "", lang
        )
        rows.append(copied)
    return rows, entry, is_stale


async def _load_standings(
    app: FastAPI,
    *,
    code: str,
    season: int,
) -> tuple[dict[str, Any], cache.CacheEntry, bool]:
    cache_key = f"standings:{code}:{season}"
    provider: FootballDataProvider = app.state.provider

    async def fetch_and_prepare() -> tuple[dict[str, Any], int]:
        standings_data = await provider.get_standings(code, season)
        value = _normalize_provider_standings(standings_data, season)
        snapshot = getattr(app.state, "matches_snapshot", None)
        code_matches = snapshot.get(code) if isinstance(snapshot, dict) else None
        now_dt = datetime.fromtimestamp(time.time(), tz=timezone.utc)
        ttl = compute_standings_ttl(code, code_matches, now_dt)
        return value, ttl

    entry, is_stale = await _resolve_cached_entry(app, cache_key, fetch_and_prepare)
    raw_value = entry.value if isinstance(entry.value, dict) else {}
    raw_rows = raw_value.get("standings")
    rows = (
        [dict(row) for row in raw_rows if isinstance(row, dict)]
        if isinstance(raw_rows, list)
        else []
    )
    body = {
        "season": raw_value.get("season", season),
        "competition_logo": _safe_logo_url(raw_value.get("competition_logo")),
        "standings": rows,
    }
    return body, entry, is_stale


def _prewarm_enabled() -> bool:
    if str(APP_ENV).strip().lower() == "test":
        return False
    raw = os.getenv("PREWARM", "").strip().lower()
    if raw in {"0", "false"}:
        return False
    return True


async def _prewarm(app: FastAPI) -> None:
    today = datetime.now(CASABLANCA_TZ).date()
    try:
        await _load_scores(
            app,
            league_id=None,
            start=today,
            end=today,
            live=False,
            lang="fr",
        )
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning(
            "Préchauffage: étape scores en échec (%s)",
            type(exc).__name__,
        )
    for competition in competitions_catalog.enabled_competitions():
        try:
            season = competitions_catalog.season_for(competition.code, today)
            await _load_standings(app, code=competition.code, season=season)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning(
                "Préchauffage: étape classement %s en échec (%s)",
                competition.code,
                type(exc).__name__,
            )


def _log_prewarm_task_result(task: asyncio.Task[Any], app: FastAPI) -> None:
    if task.cancelled():
        if getattr(app.state, "shutting_down", False):
            logger.info("Préchauffage annulé pendant l'arrêt normal")
        else:
            logger.warning("Préchauffage annulé prématurément")
        return
    error = task.exception()
    if error is not None:
        logger.error(
            "Préchauffage terminé avec une erreur (%s)",
            type(error).__name__,
        )
    elif getattr(app.state, "shutting_down", False):
        logger.info("Préchauffage terminé pendant l'arrêt")


def _merge_matches_snapshot(app: FastAPI, rows: list[dict[str, Any]]) -> None:
    """Fusionne les matchs par code de compétition dans l'instantané (sans await).

    Remplace entièrement l'entrée de chaque code présent dans la réponse et
    laisse intactes les entrées des autres codes. Les dicts sont copiés afin
    de ne jamais muter le cache.
    """
    snapshot = getattr(app.state, "matches_snapshot", None)
    if not isinstance(snapshot, dict):
        snapshot = {}
        app.state.matches_snapshot = snapshot
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = _match_competition_code(row)
        if code is None:
            continue
        grouped.setdefault(code, []).append(row)
    for code, code_rows in grouped.items():
        snapshot[code] = [dict(row) for row in code_rows]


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
    rows, entry, is_stale = await _load_scores(
        request.app,
        league_id=league,
        start=start,
        end=end,
        live=live,
        lang=lang,
    )
    if start <= today <= end:
        _merge_matches_snapshot(request.app, rows)
    _apply_cache_headers(response, entry, is_stale)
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

    body, entry, is_stale = await _load_standings(
        request.app,
        code=code,
        season=season,
    )
    updated_at = _entry_updated_at_iso(entry)
    _apply_cache_headers(response, entry, is_stale)
    return {
        "season": body["season"],
        "competition_logo": body["competition_logo"],
        "standings": body["standings"],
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
        "cache_entries": await _cache_entry_count(request.app.state.cache),
    }


# L'horloge de démarrage est initialisée à l'import pour les métriques de processus.
app.state.process_started_monotonic = time.monotonic()


# --- Clubs (/api/teams) ---

TEAM_TTL = 86400
TEAM_MATCHES_TTL = 3600
FIXTURE_H2H_TTL = 86400


def _safe_website_url(value: Any) -> str | None:
    """URL de site officiel, uniquement si http(s) absolue valide."""
    if not isinstance(value, str):
        return None
    candidate = value.strip()
    if not candidate:
        return None
    try:
        parsed = urllib.parse.urlsplit(candidate)
    except ValueError:
        return None
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None
    return candidate


def _parse_provider_positive_int(value: Any) -> int | None:
    """Convertit un provider_id numérique positif en int, sinon None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str):
        candidate = value.strip()
        if candidate.isdigit():
            try:
                parsed = int(candidate)
            except ValueError:
                return None
            return parsed if parsed > 0 else None
    return None


def _normalize_provider_club(club: Any) -> dict[str, Any]:
    """Normalise un ProviderClub vers le contrat public /api/teams."""
    club_id = _parse_provider_positive_int(getattr(club, "provider_id", None))
    if club_id is None:
        club_id = 0
    squad: list[dict[str, Any]] = []
    for player in getattr(club, "players", ()) or ():
        player_id = _parse_provider_positive_int(getattr(player, "provider_id", None))
        if player_id is None:
            continue
        squad.append(
            {
                "id": player_id,
                "name": getattr(player, "name", None),
                "position": getattr(player, "position", None),
                "nationality": getattr(player, "nationality", None),
            }
        )
    return {
        "id": club_id,
        "name": getattr(club, "name", None),
        "short_name": getattr(club, "short_name", None),
        "logo": _safe_logo_url(getattr(club, "logo", None)),
        "country": getattr(club, "country", None),
        "founded": getattr(club, "founded", None),
        "stadium": getattr(club, "stadium", None),
        "website": _safe_website_url(getattr(club, "website", None)),
        "coach": getattr(club, "coach", None),
        "coach_nationality": getattr(club, "coach_nationality", None),
        "colors": getattr(club, "colors", None),
        "squad": squad,
    }


async def _load_team(
    app: FastAPI,
    team_id: int,
) -> tuple[dict[str, Any], cache.CacheEntry, bool]:
    cache_key = f"team:{team_id}"
    provider: FootballDataProvider = app.state.provider

    async def fetch_and_prepare() -> tuple[dict[str, Any], int]:
        club = await provider.get_club(team_id)
        if club is None:
            return {"found": False}, TEAM_TTL
        return {"found": True, "team": _normalize_provider_club(club)}, TEAM_TTL

    entry, is_stale = await _resolve_cached_entry(app, cache_key, fetch_and_prepare)
    value = entry.value if isinstance(entry.value, dict) else {}
    return value, entry, is_stale


async def _load_team_matches(
    app: FastAPI,
    *,
    team_id: int,
    start: date,
    end: date,
    lang: str,
) -> tuple[list[dict[str, Any]], cache.CacheEntry, bool]:
    cache_key = f"team:{team_id}:matches:{start}:{end}"
    provider: FootballDataProvider = app.state.provider

    async def fetch_and_prepare() -> tuple[list[dict[str, Any]], int]:
        matches = await provider.get_team_matches(team_id, start, end)
        normalized = [_normalize_provider_match(match) for match in matches]
        normalized.sort(key=lambda row: row.get("timestamp") or 0)
        return normalized, TEAM_MATCHES_TTL

    entry, is_stale = await _resolve_cached_entry(app, cache_key, fetch_and_prepare)
    raw_rows = entry.value if isinstance(entry.value, list) else []
    rows: list[dict[str, Any]] = []
    for row in raw_rows:
        if not isinstance(row, dict):
            continue
        copied = dict(row)
        copied["status_label"] = localized_status_label(
            copied.get("status") or "", lang
        )
        rows.append(copied)
    return rows, entry, is_stale


async def _load_fixture_h2h(
    app: FastAPI,
    *,
    fixture_id: int,
    lang: str,
) -> tuple[list[dict[str, Any]], cache.CacheEntry, bool]:
    cache_key = f"fixture:{fixture_id}:h2h"
    provider: FootballDataProvider = app.state.provider

    async def fetch_and_prepare() -> tuple[list[dict[str, Any]], int]:
        matches = await provider.get_head2head(fixture_id, 50)
        normalized = [_normalize_provider_match(match) for match in matches]
        return normalized, FIXTURE_H2H_TTL

    entry, is_stale = await _resolve_cached_entry(app, cache_key, fetch_and_prepare)
    raw_rows = entry.value if isinstance(entry.value, list) else []
    rows: list[dict[str, Any]] = []
    for row in raw_rows:
        if not isinstance(row, dict):
            continue
        copied = dict(row)
        copied["status_label"] = localized_status_label(
            copied.get("status") or "", lang
        )
        rows.append(copied)
    return rows, entry, is_stale


@app.get("/api/teams/{team_id}")
async def team_detail(
    request: Request,
    response: Response,
    team_id: int = Path(..., ge=1),
):
    value, entry, is_stale = await _load_team(request.app, team_id)
    _apply_cache_headers(response, entry, is_stale)
    if not value.get("found"):
        raise HTTPException(status_code=404, detail="Équipe introuvable.")
    team = value.get("team")
    return team if isinstance(team, dict) else {}


@app.get("/api/teams/{team_id}/matches")
async def team_matches(
    request: Request,
    response: Response,
    team_id: int = Path(..., ge=1),
    lang: str = Query("fr", pattern="^(fr|en|ar)$"),
):
    start = datetime.now(CASABLANCA_TZ).date()
    end = start + timedelta(days=60)
    rows, entry, is_stale = await _load_team_matches(
        request.app,
        team_id=team_id,
        start=start,
        end=end,
        lang=lang,
    )
    _apply_cache_headers(response, entry, is_stale)
    return rows


RESULTS_STATUSES = frozenset({"FINISHED", "AWARDED"})
RESULTS_LIMIT = 4


def _result_timestamp_key(row: dict[str, Any]) -> float:
    timestamp = row.get("timestamp")
    if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)):
        return float("-inf")
    return float(timestamp)


@app.get("/api/teams/{team_id}/results")
async def team_results(
    request: Request,
    response: Response,
    team_id: int = Path(..., ge=1),
    lang: str = Query("fr", pattern="^(fr|en|ar)$"),
):
    today = datetime.now(CASABLANCA_TZ).date()
    start = today - timedelta(days=120)
    rows, entry, is_stale = await _load_team_matches(
        request.app,
        team_id=team_id,
        start=start,
        end=today,
        lang=lang,
    )
    results = [
        row
        for row in rows
        if isinstance(row, dict) and _match_status(row) in RESULTS_STATUSES
    ]
    results.sort(key=_result_timestamp_key, reverse=True)
    _apply_cache_headers(response, entry, is_stale)
    return results[:RESULTS_LIMIT]


@app.get("/api/fixtures/{fixture_id}/h2h")
async def fixture_h2h(
    request: Request,
    response: Response,
    fixture_id: int = Path(..., ge=1),
    lang: str = Query("fr", pattern="^(fr|en|ar)$"),
):
    rows, entry, is_stale = await _load_fixture_h2h(
        request.app,
        fixture_id=fixture_id,
        lang=lang,
    )
    _apply_cache_headers(response, entry, is_stale)
    return rows
