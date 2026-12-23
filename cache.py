"""
Pitchside — module de cache interchangeable.

Ce module est autonome : il n'importe pas ``main`` et ne dépend que de la
bibliothèque standard au moment de l'import. Le paquet ``redis`` n'est importé
que paresseusement, au moment de créer un client Redis.

Trois implémentations du protocole ``CacheStore`` sont fournies :

- ``MemoryCacheStore`` : cache en mémoire borné (capacité maximale), avec
  fenêtre « stale » bornée et backoffs en mémoire ;
- ``RedisCacheStore`` : cache Redis asynchrone, valeurs sérialisées en JSON ;
- ``ResilientCacheStore`` : enveloppe un stockage primaire (ex. Redis) et un
  stockage de repli (ex. mémoire), avec période de cooldown après erreur.

Aucune URL Redis ni aucun identifiant n'est jamais journalisé.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import math
import os
import time
from dataclasses import dataclass
from typing import Any, Callable, Protocol, runtime_checkable

logger = logging.getLogger("pitchside.cache")

KEY_PREFIX = "pitchside:"
DEFAULT_MAX_ENTRIES = 500
DEFAULT_REDIS_COOLDOWN = 30.0
DEFAULT_REDIS_CONNECT_TIMEOUT = 1.0
DEFAULT_REDIS_SOCKET_TIMEOUT = 1.0


@dataclass(frozen=True, slots=True)
class CacheEntry:
    """Entrée de cache horodatée.

    ``stored_at``, ``expires_at`` et ``stale_until`` sont des timestamps epoch
    en secondes (``time.time()``). L'entrée est fraîche tant que
    ``now < expires_at`` ; elle reste utilisable en mode « stale » jusqu'à
    ``stale_until`` (exclu).
    """

    value: Any
    stored_at: float
    expires_at: float
    stale_until: float

    def is_fresh(self, now: float | None = None) -> bool:
        """Retourne True si l'entrée est encore fraîche.

        À l'instant exact d'expiration (``now == expires_at``), l'entrée n'est
        plus considérée comme fraîche.
        """
        if now is None:
            now = time.time()
        return now < self.expires_at


@runtime_checkable
class CacheStore(Protocol):
    """Interface asynchrone commune aux stockages de cache.

    Les implémentations retournent une entrée si elle est fraîche ou périmée
    mais encore strictement avant ``stale_until`` ; sinon ``None``.

    ``lock(key)`` retourne un verrou ``asyncio.Lock`` **local au processus**
    (non distribué entre plusieurs instances ou workers).
    """

    async def get(self, key: str) -> CacheEntry | None:
        ...

    async def set(
        self,
        key: str,
        value: Any,
        ttl: float,
        stale_ttl: float = 0.0,
    ) -> None:
        ...

    async def set_backoff(self, key: str, seconds: float) -> None:
        ...

    async def get_backoff(self, key: str) -> float | None:
        ...

    async def purge_expired(self) -> int:
        ...

    async def aclose(self) -> None:
        ...

    def lock(self, key: str) -> asyncio.Lock:
        ...


class MemoryCacheStore:
    """Cache en mémoire borné, protégé par un verrou asynchrone.

    - ``get`` ne supprime pas les entrées expirées : il retourne simplement
      ``None`` au-delà de ``stale_until``.
    - ``set`` évince l'entrée la plus ancienne (plus petit ``stored_at``)
      lorsqu'une nouvelle clé est insérée alors que la capacité est atteinte.
    - ``purge_expired`` retire les entrées dont ``stale_until <= now`` et
      nettoie les backoffs expirés (sans les compter dans le retour).
    - ``lock(key)`` fournit un verrou **local au processus**, partagé par clé
      au sein de cette instance.
    """

    def __init__(self, max_entries: int = DEFAULT_MAX_ENTRIES) -> None:
        self._max_entries = max(1, int(max_entries))
        self._entries: dict[str, CacheEntry] = {}
        self._backoffs: dict[str, float] = {}
        self._lock = asyncio.Lock()
        self._key_locks: dict[str, asyncio.Lock] = {}

    async def get(self, key: str) -> CacheEntry | None:
        async with self._lock:
            entry = self._entries.get(key)
        if entry is None:
            return None
        now = time.time()
        if entry.is_fresh(now) or now < entry.stale_until:
            return entry
        return None

    async def set(
        self,
        key: str,
        value: Any,
        ttl: float,
        stale_ttl: float = 0.0,
    ) -> None:
        now = time.time()
        effective_stale_ttl = max(0.0, stale_ttl)
        expires_at = now + ttl
        stale_until = expires_at + effective_stale_ttl
        entry = CacheEntry(
            value=value,
            stored_at=now,
            expires_at=expires_at,
            stale_until=stale_until,
        )
        async with self._lock:
            if key not in self._entries and len(self._entries) >= self._max_entries:
                oldest_key = min(
                    self._entries,
                    key=lambda existing: self._entries[existing].stored_at,
                )
                del self._entries[oldest_key]
            self._entries[key] = entry

    async def set_backoff(self, key: str, seconds: float) -> None:
        deadline = time.time() + seconds
        async with self._lock:
            self._backoffs[key] = deadline

    async def get_backoff(self, key: str) -> float | None:
        now = time.time()
        async with self._lock:
            deadline = self._backoffs.get(key)
            if deadline is None:
                return None
            remaining = deadline - now
            if remaining > 0:
                return remaining
            self._backoffs.pop(key, None)
            return None

    async def purge_expired(self) -> int:
        now = time.time()
        async with self._lock:
            expired = [
                key
                for key, entry in self._entries.items()
                if entry.stale_until <= now
            ]
            for key in expired:
                self._entries.pop(key, None)

            expired_backoffs = [
                key
                for key, deadline in self._backoffs.items()
                if deadline <= now
            ]
            for key in expired_backoffs:
                self._backoffs.pop(key, None)

            return len(expired)

    async def aclose(self) -> None:
        """Vide les entrées et les backoffs (idempotent).

        Les verrous par clé ne sont pas supprimés afin de ne pas casser une
        éventuelle synchronisation en cours.
        """
        async with self._lock:
            self._entries.clear()
            self._backoffs.clear()

    def lock(self, key: str) -> asyncio.Lock:
        """Retourne un verrou local au processus, partagé par clé."""
        lock = self._key_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._key_locks[key] = lock
        return lock


def _parse_redis_entry(raw: Any) -> CacheEntry | None:
    """Reconstruit une ``CacheEntry`` depuis une enveloppe JSON Redis.

    Accepte ``str`` ou ``bytes``. Retourne ``None`` si la valeur est absente,
    corrompue ou invalide, sans lever d'exception.
    """
    if raw is None:
        return None
    if isinstance(raw, (bytes, bytearray)):
        try:
            raw = bytes(raw).decode("utf-8")
        except UnicodeDecodeError:
            return None
    if not isinstance(raw, str):
        return None
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    try:
        value = data["value"]
        stored_at = float(data["stored_at"])
        expires_at = float(data["expires_at"])
        stale_until = float(data["stale_until"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (
        math.isfinite(stored_at)
        and math.isfinite(expires_at)
        and math.isfinite(stale_until)
    ):
        return None
    return CacheEntry(
        value=value,
        stored_at=stored_at,
        expires_at=expires_at,
        stale_until=stale_until,
    )


class RedisCacheStore:
    """Cache adossé à Redis (``redis.asyncio``), avec repli mémoire possible.

    Le paquet ``redis`` n'est importé que si aucun ``client`` n'est fourni.
    Fournir ``client`` permet d'utiliser un faux client sans dépendre de
    ``redis``.

    **Sérialisation JSON** : les valeurs stockées sont encodées avec
    ``json.dumps`` dans une enveloppe
    ``{"value": ..., "stored_at": ..., "expires_at": ..., "stale_until": ...}``.
    Les valeurs DOIVENT donc être sérialisables en JSON (les tuples
    deviennent des listes, les clés non textuelles sont converties, etc.).

    L'URL Redis et les identifiants ne sont jamais journalisés.

    ``lock(key)`` fournit un verrou **local au processus** (non distribué
    entre plusieurs instances ou workers).
    """

    def __init__(
        self,
        url: str | None = None,
        *,
        client: Any | None = None,
        key_prefix: str = KEY_PREFIX,
        connect_timeout: float = DEFAULT_REDIS_CONNECT_TIMEOUT,
        socket_timeout: float = DEFAULT_REDIS_SOCKET_TIMEOUT,
    ) -> None:
        self._key_prefix = key_prefix
        self._backoff_prefix = f"{key_prefix}backoff:"
        self._closed = False
        self._key_locks: dict[str, asyncio.Lock] = {}

        if client is not None:
            self._client = client
            return

        effective_url = (
            url if url is not None else os.getenv("REDIS_URL", "")
        ).strip()
        if not effective_url:
            raise ValueError(
                "URL Redis absente : configurez REDIS_URL ou fournissez un client."
            )

        # Import paresseux : le module cache doit s'importer sans le paquet redis.
        import redis.asyncio as redis_asyncio

        self._client = redis_asyncio.from_url(
            effective_url,
            decode_responses=True,
            socket_connect_timeout=connect_timeout,
            socket_timeout=socket_timeout,
        )

    def _full_key(self, key: str) -> str:
        return f"{self._key_prefix}{key}"

    def _backoff_key(self, key: str) -> str:
        return f"{self._backoff_prefix}{key}"

    async def get(self, key: str) -> CacheEntry | None:
        raw = await self._client.get(self._full_key(key))
        entry = _parse_redis_entry(raw)
        if entry is None:
            return None
        now = time.time()
        if entry.is_fresh(now) or now < entry.stale_until:
            return entry
        return None

    async def set(
        self,
        key: str,
        value: Any,
        ttl: float,
        stale_ttl: float = 0.0,
    ) -> None:
        now = time.time()
        effective_stale_ttl = max(0.0, stale_ttl)
        expires_at = now + ttl
        stale_until = expires_at + effective_stale_ttl
        payload = json.dumps(
            {
                "value": value,
                "stored_at": now,
                "expires_at": expires_at,
                "stale_until": stale_until,
            }
        )
        total_ttl = ttl + effective_stale_ttl
        full_key = self._full_key(key)
        if total_ttl > 0:
            ex = max(1, math.ceil(total_ttl))
            await self._client.set(full_key, payload, ex=ex)
        else:
            await self._client.set(full_key, payload)

    async def set_backoff(self, key: str, seconds: float) -> None:
        deadline = time.time() + seconds
        ttl = max(1, math.ceil(seconds))
        await self._client.set(self._backoff_key(key), str(deadline), ex=ttl)

    async def get_backoff(self, key: str) -> float | None:
        backoff_key = self._backoff_key(key)
        raw = await self._client.get(backoff_key)
        if raw is None:
            return None
        if isinstance(raw, (bytes, bytearray)):
            try:
                raw = bytes(raw).decode("utf-8")
            except UnicodeDecodeError:
                return None
        if not isinstance(raw, str):
            return None
        try:
            deadline = float(raw)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(deadline):
            return None
        remaining = deadline - time.time()
        if remaining > 0:
            return remaining
        await self._client.delete(backoff_key)
        return None

    async def _iter_keys(self, pattern: str):
        """Itère les clés Redis via ``scan_iter`` si disponible, sinon ``keys``."""
        client = self._client
        scan_iter = getattr(client, "scan_iter", None)
        if callable(scan_iter):
            iterator = scan_iter(match=pattern)
            if inspect.isawaitable(iterator):
                iterator = await iterator
            if hasattr(iterator, "__aiter__"):
                async for item in iterator:
                    yield item
            else:
                for item in iterator:
                    yield item
            return

        keys_method = getattr(client, "keys", None)
        if not callable(keys_method):
            return
        keys_result = keys_method(pattern)
        if inspect.isawaitable(keys_result):
            keys_result = await keys_result
        for item in keys_result:
            yield item

    async def purge_expired(self) -> int:
        now = time.time()
        pattern = f"{self._key_prefix}*"
        removed = 0
        async for raw_key in self._iter_keys(pattern):
            if isinstance(raw_key, (bytes, bytearray)):
                try:
                    key = bytes(raw_key).decode("utf-8")
                except UnicodeDecodeError:
                    continue
            else:
                key = str(raw_key)
            if key.startswith(self._backoff_prefix):
                continue
            raw_value = await self._client.get(key)
            entry = _parse_redis_entry(raw_value)
            if entry is None:
                continue
            if entry.stale_until <= now:
                await self._client.delete(key)
                removed += 1
        return removed

    async def aclose(self) -> None:
        """Ferme le client Redis (``aclose`` si disponible, sinon ``close``)."""
        if self._closed:
            return
        client = self._client
        close = getattr(client, "aclose", None)
        if not callable(close):
            close = getattr(client, "close", None)
        if callable(close):
            result = close()
            if inspect.isawaitable(result):
                await result
        self._closed = True

    def lock(self, key: str) -> asyncio.Lock:
        """Retourne un verrou local au processus, partagé par clé."""
        lock = self._key_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._key_locks[key] = lock
        return lock


class ResilientCacheStore:
    """Cache résilient : primaire avec repli automatique sur un secondaire.

    Chaque opération tente le stockage primaire, sauf si celui-ci est en
    période de cooldown suite à une erreur récente. En cas d'exception du
    primaire, un avertissement générique est journalisé (sans URL, sans
    identifiants et sans message d'exception), le cooldown est armé, puis
    l'opération est rejouée sur le stockage de repli. Pendant le cooldown, le
    primaire n'est pas appelé du tout.

    Un « miss » (``None``) du primaire n'est pas une erreur et ne déclenche
    pas le repli. Si le repli lève une exception, celle-ci remonte.

    ``lock(key)`` fournit un verrou **local au processus** (non distribué
    entre plusieurs instances ou workers).
    """

    def __init__(
        self,
        primary: CacheStore,
        fallback: CacheStore,
        cooldown: float = DEFAULT_REDIS_COOLDOWN,
        *,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.cooldown = cooldown
        self._clock: Callable[[], float] = clock or time.monotonic
        self._unavailable_until: float | None = None
        self._key_locks: dict[str, asyncio.Lock] = {}

    def _in_cooldown(self) -> bool:
        if self._unavailable_until is None:
            return False
        return self._clock() < self._unavailable_until

    def _arm_cooldown(self) -> None:
        self._unavailable_until = self._clock() + self.cooldown

    def _log_primary_failure(self, operation: str, exc: BaseException) -> None:
        # Avertissement générique : jamais d'URL, d'identifiants ni de str(exc).
        logger.warning(
            "Cache primaire indisponible pendant %s (%s) ; repli sur le cache secondaire.",
            operation,
            type(exc).__name__,
        )

    async def _run(self, operation: str, *args: Any, **kwargs: Any) -> Any:
        if self._in_cooldown():
            return await getattr(self.fallback, operation)(*args, **kwargs)

        try:
            result = await getattr(self.primary, operation)(*args, **kwargs)
        except Exception as exc:
            self._log_primary_failure(operation, exc)
            self._arm_cooldown()
            return await getattr(self.fallback, operation)(*args, **kwargs)

        self._unavailable_until = None
        return result

    async def get(self, key: str) -> CacheEntry | None:
        return await self._run("get", key)

    async def set(
        self,
        key: str,
        value: Any,
        ttl: float,
        stale_ttl: float = 0.0,
    ) -> None:
        await self._run("set", key, value, ttl, stale_ttl)

    async def set_backoff(self, key: str, seconds: float) -> None:
        await self._run("set_backoff", key, seconds)

    async def get_backoff(self, key: str) -> float | None:
        return await self._run("get_backoff", key)

    async def purge_expired(self) -> int:
        return await self._run("purge_expired")

    async def aclose(self) -> None:
        """Ferme le primaire selon la logique de cooldown, puis toujours le repli."""
        try:
            if not self._in_cooldown():
                try:
                    await self.primary.aclose()
                    self._unavailable_until = None
                except Exception as exc:
                    self._log_primary_failure("aclose", exc)
                    self._arm_cooldown()
        finally:
            await self.fallback.aclose()

    def lock(self, key: str) -> asyncio.Lock:
        """Retourne un verrou local au processus, partagé par clé."""
        lock = self._key_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._key_locks[key] = lock
        return lock


def create_cache_store() -> CacheStore:
    """Crée le stockage de cache selon ``REDIS_URL`` (lu à l'appel).

    - ``REDIS_URL`` absente ou vide : ``MemoryCacheStore``.
    - Paquet ``redis`` absent : avertissement générique, puis cache mémoire
      (le démarrage n'est jamais empêché).
    - ``REDIS_URL`` présente et client Redis constructible :
      ``ResilientCacheStore(RedisCacheStore(...), MemoryCacheStore())``.
    - Toute autre erreur de construction du client Redis : avertissement
      générique, puis cache mémoire.

    L'URL Redis n'est jamais journalisée.
    """
    url = os.getenv("REDIS_URL", "").strip()
    if not url:
        return MemoryCacheStore()

    try:
        # Vérification paresseuse de la disponibilité du paquet redis.
        import redis.asyncio  # noqa: F401
    except (ImportError, ModuleNotFoundError):
        logger.warning(
            "Paquet redis absent ; utilisation du cache mémoire à la place de Redis."
        )
        return MemoryCacheStore()

    try:
        redis_store = RedisCacheStore(url=url)
    except Exception as exc:
        logger.warning(
            "Initialisation du cache Redis impossible (%s) ; utilisation du cache mémoire.",
            type(exc).__name__,
        )
        return MemoryCacheStore()

    return ResilientCacheStore(redis_store, MemoryCacheStore())


__all__ = [
    "KEY_PREFIX",
    "DEFAULT_MAX_ENTRIES",
    "DEFAULT_REDIS_COOLDOWN",
    "DEFAULT_REDIS_CONNECT_TIMEOUT",
    "DEFAULT_REDIS_SOCKET_TIMEOUT",
    "CacheEntry",
    "CacheStore",
    "MemoryCacheStore",
    "RedisCacheStore",
    "ResilientCacheStore",
    "create_cache_store",
]
