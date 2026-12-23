"""Tests unitaires de ``cache.py`` (racine du dépôt).

Aucun appel réseau et aucun ``sleep`` : l'horloge est contrôlée soit via
l'argument ``clock=`` de ``ResilientCacheStore``, soit en remplaçant
``cache.time`` par un faux objet exposant ``time()``. Le client Redis est un
faux client en mémoire passé via ``client=`` (le paquet ``redis`` n'est jamais
requis).
"""

from __future__ import annotations

import builtins
import logging
import math
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cache  # noqa: E402


# ---------------------------------------------------------------------------
# Utilitaires de test
# ---------------------------------------------------------------------------


class FakeTime:
    """Faux module ``time`` remplaçant ``cache.time`` via monkeypatch."""

    def __init__(self, now: float = 1000.0) -> None:
        self.now = float(now)

    def time(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def install_fake_time(monkeypatch: pytest.MonkeyPatch, start: float = 1000.0) -> FakeTime:
    fake = FakeTime(start)
    monkeypatch.setattr(cache, "time", fake)
    return fake


class FakeRedisClient:
    """Client Redis asynchrone en mémoire (sans paquet ``redis``)."""

    def __init__(self) -> None:
        self.data: dict[Any, Any] = {}
        self.set_calls: list[tuple[str, Any, int | None]] = []
        self.get_calls: list[str] = []
        self.delete_calls: list[str] = []

    async def get(self, key: str) -> Any:
        self.get_calls.append(key)
        return self.data.get(key)

    async def set(self, key: str, value: Any, ex: int | None = None) -> None:
        self.set_calls.append((key, value, ex))
        self.data[key] = value

    async def delete(self, key: str) -> int:
        self.delete_calls.append(key)
        return 1 if self.data.pop(key, None) is not None else 0

    def scan_iter(self, match: str | None = None):
        import fnmatch

        pattern = match or "*"
        return [key for key in list(self.data) if fnmatch.fnmatchcase(key, pattern)]

    async def keys(self, pattern: str = "*") -> list[Any]:
        import fnmatch

        return [key for key in list(self.data) if fnmatch.fnmatchcase(key, pattern)]

    async def aclose(self) -> None:
        pass


class FakeStore:
    """Stockage de test pour ``ResilientCacheStore`` (appels comptés)."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[tuple[Any, ...]] = []
        self.values: dict[str, Any] = {}
        self.backoffs: dict[str, float] = {}
        self.purge_result = 0
        self.closed = False

    def _maybe_fail(self) -> None:
        if self.error is not None:
            raise self.error

    async def get(self, key: str) -> Any:
        self.calls.append(("get", key))
        self._maybe_fail()
        return self.values.get(key)

    async def set(
        self, key: str, value: Any, ttl: float, stale_ttl: float = 0.0
    ) -> None:
        self.calls.append(("set", key, value, ttl, stale_ttl))
        self._maybe_fail()
        self.values[key] = value

    async def set_backoff(self, key: str, seconds: float) -> None:
        self.calls.append(("set_backoff", key, seconds))
        self._maybe_fail()
        self.backoffs[key] = seconds

    async def get_backoff(self, key: str) -> float | None:
        self.calls.append(("get_backoff", key))
        self._maybe_fail()
        return self.backoffs.get(key)

    async def purge_expired(self) -> int:
        self.calls.append(("purge_expired",))
        self._maybe_fail()
        return self.purge_result

    async def aclose(self) -> None:
        self.calls.append(("aclose",))
        self._maybe_fail()
        self.closed = True


# ---------------------------------------------------------------------------
# 1. MemoryCacheStore
# ---------------------------------------------------------------------------


async def test_memory_get_fresh_stale_none_et_entree_non_supprimee(
    monkeypatch: pytest.MonkeyPatch,
):
    fake_time = install_fake_time(monkeypatch, 100.0)
    store = cache.MemoryCacheStore()
    await store.set("k", {"v": 1}, ttl=10.0, stale_ttl=5.0)

    # Fraîche tant que now < expires_at (110).
    entry = await store.get("k")
    assert entry is not None
    assert entry.value == {"v": 1}
    assert entry.stored_at == 100.0
    assert entry.expires_at == 110.0
    assert entry.stale_until == 115.0
    assert entry.is_fresh(fake_time.time()) is True

    fake_time.now = 109.999
    entry = await store.get("k")
    assert entry is not None
    assert entry.is_fresh(fake_time.time()) is True

    # Périmée mais encore utilisable tant que now < stale_until (115).
    fake_time.now = 110.0
    entry = await store.get("k")
    assert entry is not None
    assert entry.value == {"v": 1}
    assert entry.is_fresh(fake_time.time()) is False

    fake_time.now = 114.999
    entry = await store.get("k")
    assert entry is not None
    assert entry.is_fresh(fake_time.time()) is False

    # None à l'instant exact stale_until et au-delà.
    fake_time.now = 115.0
    assert await store.get("k") is None
    fake_time.now = 200.0
    assert await store.get("k") is None

    # get ne supprime pas l'entrée expirée.
    assert "k" in store._entries
    assert await store.get("k") is None
    assert "k" in store._entries


async def test_memory_eviction_retire_la_cle_la_plus_ancienne(
    monkeypatch: pytest.MonkeyPatch,
):
    fake_time = install_fake_time(monkeypatch, 100.0)
    store = cache.MemoryCacheStore(max_entries=3)

    await store.set("k1", "v1", ttl=1000.0)
    fake_time.now = 101.0
    await store.set("k2", "v2", ttl=1000.0)
    fake_time.now = 102.0
    await store.set("k3", "v3", ttl=1000.0)
    fake_time.now = 103.0
    await store.set("k4", "v4", ttl=1000.0)

    assert set(store._entries) == {"k2", "k3", "k4"}
    assert await store.get("k1") is None
    for key, expected in (("k2", "v2"), ("k3", "v3"), ("k4", "v4")):
        entry = await store.get(key)
        assert entry is not None
        assert entry.value == expected


async def test_memory_backoff_decroit_expire_et_nettoie(
    monkeypatch: pytest.MonkeyPatch,
):
    fake_time = install_fake_time(monkeypatch, 100.0)
    store = cache.MemoryCacheStore()

    assert await store.get_backoff("inconnue") is None

    await store.set_backoff("k", 10.0)
    assert await store.get_backoff("k") == pytest.approx(10.0)

    fake_time.now = 104.0
    assert await store.get_backoff("k") == pytest.approx(6.0)

    # À l'instant exact d'expiration : None et entrée nettoyée.
    fake_time.now = 110.0
    assert await store.get_backoff("k") is None
    assert "k" not in store._backoffs
    fake_time.now = 111.0
    assert await store.get_backoff("k") is None


async def test_memory_purge_expired_melange_entrees_et_backoffs(
    monkeypatch: pytest.MonkeyPatch,
):
    fake_time = install_fake_time(monkeypatch, 100.0)
    store = cache.MemoryCacheStore()

    # stale_until respectifs : 200 (fraîche), 210 (périmée mais pas expirée),
    # 130 (expirée), 150 (exactement à stale_until au moment du purge).
    await store.set("fraiche", "f", ttl=100.0, stale_ttl=0.0)
    await store.set("stale", "s", ttl=10.0, stale_ttl=100.0)
    await store.set("expiree", "e", ttl=10.0, stale_ttl=20.0)
    await store.set("limite", "l", ttl=10.0, stale_ttl=40.0)

    await store.set_backoff("backoff_expire", 20.0)  # deadline 120
    await store.set_backoff("backoff_actif", 100.0)  # deadline 200

    fake_time.now = 150.0
    removed = await store.purge_expired()

    # Seules les entrées dont stale_until <= now sont comptées.
    assert removed == 2
    assert set(store._entries) == {"fraiche", "stale"}
    # Backoff expiré nettoyé sans être compté ; backoff actif conservé.
    assert set(store._backoffs) == {"backoff_actif"}
    assert await store.get_backoff("backoff_actif") == pytest.approx(50.0)

    entry_fraiche = await store.get("fraiche")
    assert entry_fraiche is not None
    assert entry_fraiche.is_fresh(fake_time.time()) is True
    entry_stale = await store.get("stale")
    assert entry_stale is not None
    assert entry_stale.is_fresh(fake_time.time()) is False

    # Second purge : rien de plus à retirer.
    assert await store.purge_expired() == 0


async def test_memory_purge_expired_backoffs_seuls_retourne_zero(
    monkeypatch: pytest.MonkeyPatch,
):
    fake_time = install_fake_time(monkeypatch, 100.0)
    store = cache.MemoryCacheStore()
    await store.set_backoff("bo", 5.0)

    fake_time.now = 105.0
    assert await store.purge_expired() == 0
    assert "bo" not in store._backoffs


async def test_memory_lock_meme_cle_memes_verrous_et_isolation_par_instance():
    store1 = cache.MemoryCacheStore()
    store2 = cache.MemoryCacheStore()

    assert store1.lock("a") is store1.lock("a")
    assert store1.lock("a") is not store1.lock("b")
    assert store1.lock("a") is not store2.lock("a")
    assert store2.lock("a") is store2.lock("a")


# ---------------------------------------------------------------------------
# 2. RedisCacheStore avec faux client en mémoire
# ---------------------------------------------------------------------------


async def test_redis_set_get_aller_retour_json_et_metadonnees(
    monkeypatch: pytest.MonkeyPatch,
):
    fake_time = install_fake_time(monkeypatch, 1000.0)
    fake = FakeRedisClient()
    store = cache.RedisCacheStore(client=fake)

    value = {"match": {"home": 2, "away": 1}, "tags": ("live", "PL")}
    await store.set("match:1", value, ttl=10.0, stale_ttl=5.0)

    # Préfixe côté client et TTL total transmis à Redis.
    assert list(fake.data) == ["pitchside:match:1"]
    key, payload, ex = fake.set_calls[-1]
    assert key == "pitchside:match:1"
    assert isinstance(payload, str)
    assert ex == 15 == math.ceil(10.0 + 5.0)

    entry = await store.get("match:1")
    assert entry is not None
    # Les tuples deviennent des listes via JSON.
    assert entry.value == {"match": {"home": 2, "away": 1}, "tags": ["live", "PL"]}
    assert entry.stored_at == 1000.0
    assert entry.expires_at == 1010.0
    assert entry.stale_until == 1015.0
    assert entry.is_fresh(fake_time.time()) is True
    assert fake.get_calls == ["pitchside:match:1"]


@pytest.mark.parametrize(
    ("ttl", "stale_ttl", "expected_ex"),
    [
        pytest.param(10.0, 5.0, 15, id="entiers"),
        pytest.param(10.2, 0.3, 11, id="arrondi-superieur"),
        pytest.param(0.2, 0.5, 1, id="minimum-un"),
    ],
)
async def test_redis_set_ex_utilise_le_ttl_total(
    monkeypatch: pytest.MonkeyPatch,
    ttl: float,
    stale_ttl: float,
    expected_ex: int,
):
    install_fake_time(monkeypatch, 1000.0)
    fake = FakeRedisClient()
    store = cache.RedisCacheStore(client=fake)

    await store.set("k", "v", ttl=ttl, stale_ttl=stale_ttl)

    _, _, ex = fake.set_calls[-1]
    assert ex == expected_ex == max(1, math.ceil(ttl + stale_ttl))


async def test_redis_prefixe_et_backoff(
    monkeypatch: pytest.MonkeyPatch,
):
    fake_time = install_fake_time(monkeypatch, 1000.0)
    fake = FakeRedisClient()
    store = cache.RedisCacheStore(client=fake)

    await store.set("cle", "valeur", ttl=10.0, stale_ttl=5.0)
    await store.set_backoff("cle", 30.0)

    assert "pitchside:cle" in fake.data
    assert "pitchside:backoff:cle" in fake.data
    backoff_key, backoff_value, backoff_ex = fake.set_calls[-1]
    assert backoff_key == "pitchside:backoff:cle"
    assert backoff_value == "1030.0"
    assert backoff_ex == 30

    assert await store.get_backoff("cle") == pytest.approx(30.0)
    fake_time.now = 1010.0
    assert await store.get_backoff("cle") == pytest.approx(20.0)

    # Expiration exacte : None et suppression de la clé de backoff.
    fake_time.now = 1030.0
    assert await store.get_backoff("cle") is None
    assert "pitchside:backoff:cle" not in fake.data
    assert "pitchside:backoff:cle" in fake.delete_calls

    # Clé inconnue : None.
    assert await store.get_backoff("absente") is None
    assert fake.delete_calls.count("pitchside:backoff:absente") == 0


async def test_redis_get_fraiche_stale_none_selon_horloge(
    monkeypatch: pytest.MonkeyPatch,
):
    fake_time = install_fake_time(monkeypatch, 1000.0)
    fake = FakeRedisClient()
    store = cache.RedisCacheStore(client=fake)
    await store.set("k", {"x": 1}, ttl=10.0, stale_ttl=5.0)

    fake_time.now = 1009.999
    entry = await store.get("k")
    assert entry is not None
    assert entry.is_fresh(fake_time.time()) is True

    fake_time.now = 1010.0
    entry = await store.get("k")
    assert entry is not None
    assert entry.is_fresh(fake_time.time()) is False

    fake_time.now = 1014.999
    entry = await store.get("k")
    assert entry is not None
    assert entry.is_fresh(fake_time.time()) is False

    fake_time.now = 1015.0
    assert await store.get("k") is None
    fake_time.now = 1100.0
    assert await store.get("k") is None
    # get ne supprime pas la clé sous-jacente.
    assert "pitchside:k" in fake.data


CORRUPTED_ENVELOPES = [
    pytest.param("{pas-du-json", id="json-invalide"),
    pytest.param("[1, 2, 3]", id="json-liste"),
    pytest.param('"chaine"', id="json-chaine"),
    pytest.param("123", id="json-nombre"),
    pytest.param("null", id="json-null"),
    pytest.param("{}", id="objet-vide"),
    pytest.param(
        '{"stored_at": 1, "expires_at": 2, "stale_until": 3}', id="champ-value-absent"
    ),
    pytest.param(
        '{"value": 1, "expires_at": 2, "stale_until": 3}',
        id="champ-stored_at-absent",
    ),
    pytest.param(
        '{"value": 1, "stored_at": 1, "stale_until": 3}',
        id="champ-expires_at-absent",
    ),
    pytest.param(
        '{"value": 1, "stored_at": 1, "expires_at": 2}',
        id="champ-stale_until-absent",
    ),
    pytest.param(
        '{"value": 1, "stored_at": "abc", "expires_at": 2, "stale_until": 3}',
        id="timestamp-stored_at-texte",
    ),
    pytest.param(
        '{"value": 1, "stored_at": null, "expires_at": 2, "stale_until": 3}',
        id="timestamp-stored_at-null",
    ),
    pytest.param(
        '{"value": 1, "stored_at": [1], "expires_at": 2, "stale_until": 3}',
        id="timestamp-stored_at-liste",
    ),
    pytest.param(
        '{"value": 1, "stored_at": NaN, "expires_at": 2, "stale_until": 3}',
        id="timestamp-nan",
    ),
    pytest.param(
        '{"value": 1, "stored_at": 1, "expires_at": Infinity, "stale_until": 3}',
        id="timestamp-infini",
    ),
    pytest.param(
        '{"value": 1, "stored_at": 1, "expires_at": 2, "stale_until": -Infinity}',
        id="timestamp-moins-infini",
    ),
    pytest.param(b"\xff\xfe\x00", id="bytes-utf8-invalides"),
    pytest.param(b"{pas du json", id="bytes-json-invalide"),
    pytest.param(42, id="valeur-brute-non-textuelle"),
    pytest.param(None, id="valeur-absente"),
]


@pytest.mark.parametrize("raw", CORRUPTED_ENVELOPES)
async def test_redis_enveloppe_corrompue_ignoree_sans_exception(
    monkeypatch: pytest.MonkeyPatch, raw: Any
):
    install_fake_time(monkeypatch, 1000.0)
    fake = FakeRedisClient()
    fake.data["pitchside:k"] = raw
    store = cache.RedisCacheStore(client=fake)

    assert await store.get("k") is None


async def test_redis_set_valeur_non_serialisable_leve_type_error_sans_ecriture(
    monkeypatch: pytest.MonkeyPatch,
):
    install_fake_time(monkeypatch, 1000.0)
    fake = FakeRedisClient()
    store = cache.RedisCacheStore(client=fake)

    with pytest.raises(TypeError):
        await store.set("k", object(), ttl=10.0, stale_ttl=5.0)

    assert fake.data == {}
    assert fake.set_calls == []


# ---------------------------------------------------------------------------
# 3. ResilientCacheStore
# ---------------------------------------------------------------------------


async def test_resilient_get_echec_primaire_repli_warning_et_cooldown(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.WARNING, logger="pitchside.cache")
    now = [100.0]
    primary = FakeStore(error=RuntimeError("boom"))
    fallback = FakeStore()
    entry = cache.CacheEntry("v", 1.0, 2.0, 3.0)
    fallback.values["k"] = entry
    store = cache.ResilientCacheStore(
        primary, fallback, cooldown=30.0, clock=lambda: now[0]
    )

    result = await store.get("k")

    assert result is entry
    assert primary.calls == [("get", "k")]
    assert fallback.calls == [("get", "k")]
    assert store._unavailable_until == 130.0
    # Avertissement générique journalisé sur pitchside.cache.
    warnings = [
        r
        for r in caplog.records
        if r.name == "pitchside.cache" and r.levelno == logging.WARNING
    ]
    assert len(warnings) == 1
    assert "Cache primaire indisponible" in caplog.text
    assert "RuntimeError" in caplog.text


async def test_resilient_set_echec_primaire_repli_invoque(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.WARNING, logger="pitchside.cache")
    now = [100.0]
    primary = FakeStore(error=RuntimeError("boom"))
    fallback = FakeStore()
    store = cache.ResilientCacheStore(
        primary, fallback, cooldown=30.0, clock=lambda: now[0]
    )

    await store.set("k", "v", ttl=10.0, stale_ttl=5.0)

    assert primary.calls == [("set", "k", "v", 10.0, 5.0)]
    assert fallback.calls == [("set", "k", "v", 10.0, 5.0)]
    assert fallback.values["k"] == "v"
    assert store._unavailable_until == 130.0
    assert "Cache primaire indisponible pendant set (RuntimeError)" in caplog.text


async def test_resilient_pendant_cooldown_primaire_non_rappele_puis_reessaye(
    monkeypatch: pytest.MonkeyPatch,
):
    now = [100.0]
    primary = FakeStore(error=RuntimeError("boom"))
    fallback = FakeStore()
    store = cache.ResilientCacheStore(
        primary, fallback, cooldown=30.0, clock=lambda: now[0]
    )

    assert await store.get("k") is None
    assert len(primary.calls) == 1
    assert len(fallback.calls) == 1
    assert store._unavailable_until == 130.0

    # Pendant le cooldown : primaire non réessayé, repli utilisé directement.
    now[0] = 110.0
    assert await store.get("k") is None
    now[0] = 129.999
    assert await store.get("k") is None
    assert len(primary.calls) == 1
    assert len(fallback.calls) == 3

    # À l'expiration exacte du cooldown : primaire réessayé.
    now[0] = 130.0
    primary.error = None
    primary.values["k"] = cache.CacheEntry("primaire", 1.0, 2.0, 3.0)
    result = await store.get("k")
    assert result is primary.values["k"]
    assert len(primary.calls) == 2
    assert len(fallback.calls) == 3


async def test_resilient_succes_primaire_efface_cooldown_et_redevient_nominal(
    monkeypatch: pytest.MonkeyPatch,
):
    now = [100.0]
    primary = FakeStore(error=RuntimeError("boom"))
    fallback = FakeStore()
    store = cache.ResilientCacheStore(
        primary, fallback, cooldown=30.0, clock=lambda: now[0]
    )

    await store.get("k")
    assert store._unavailable_until == 130.0
    assert len(primary.calls) == 1
    assert len(fallback.calls) == 1

    now[0] = 130.0
    primary.error = None
    expected = cache.CacheEntry("primaire", 1.0, 2.0, 3.0)
    primary.values["k"] = expected

    assert await store.get("k") is expected
    assert store._unavailable_until is None
    assert len(primary.calls) == 2
    assert len(fallback.calls) == 1

    # Appel suivant : le primaire reste utilisé, sans repli.
    assert await store.get("k") is expected
    assert len(primary.calls) == 3
    assert len(fallback.calls) == 1
    assert store._unavailable_until is None


async def test_resilient_miss_primaire_none_ne_declenche_pas_le_repli(
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.WARNING, logger="pitchside.cache")
    now = [100.0]
    primary = FakeStore()
    fallback = FakeStore()
    fallback.values["k"] = cache.CacheEntry("repli", 1.0, 2.0, 3.0)
    store = cache.ResilientCacheStore(
        primary, fallback, cooldown=30.0, clock=lambda: now[0]
    )

    result = await store.get("k")

    assert result is None
    assert primary.calls == [("get", "k")]
    assert fallback.calls == []
    assert store._unavailable_until is None
    assert not [
        r for r in caplog.records if r.name == "pitchside.cache" and r.levelno >= logging.WARNING
    ]


async def test_resilient_log_ne_divulgue_pas_url_ni_mot_de_passe(
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.WARNING, logger="pitchside.cache")
    secret_url = "redis://user:super-secret-password@redis.example:6379/0"
    now = [100.0]
    primary = FakeStore(error=RuntimeError(f"{secret_url} boom"))
    fallback = FakeStore()
    store = cache.ResilientCacheStore(
        primary, fallback, cooldown=30.0, clock=lambda: now[0]
    )

    await store.get("k")

    warnings = [
        r
        for r in caplog.records
        if r.name == "pitchside.cache" and r.levelno == logging.WARNING
    ]
    assert len(warnings) == 1
    assert "Cache primaire indisponible" in caplog.text
    assert "RuntimeError" in caplog.text
    assert secret_url not in caplog.text
    assert "redis://" not in caplog.text
    assert "user:super-secret-password" not in caplog.text
    assert "super-secret-password" not in caplog.text
    assert "redis.example" not in caplog.text
    assert ":6379" not in caplog.text
    assert "boom" not in caplog.text


# ---------------------------------------------------------------------------
# 4. create_cache_store()
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "redis_url",
    [
        pytest.param(None, id="variable-absente"),
        pytest.param("", id="variable-vide"),
        pytest.param("   ", id="variable-espaces"),
    ],
)
def test_create_cache_store_sans_redis_url_retourne_memoire(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    redis_url: str | None,
):
    caplog.set_level(logging.WARNING, logger="pitchside.cache")
    if redis_url is None:
        monkeypatch.delenv("REDIS_URL", raising=False)
    else:
        monkeypatch.setenv("REDIS_URL", redis_url)

    store = cache.create_cache_store()

    assert isinstance(store, cache.MemoryCacheStore)
    assert not [
        r for r in caplog.records if r.name == "pitchside.cache" and r.levelno >= logging.WARNING
    ]


def test_create_cache_store_paquet_redis_absent_repli_memoire_et_warning_generique(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.WARNING, logger="pitchside.cache")
    monkeypatch.setenv(
        "REDIS_URL", "redis://user:top-secret-password@redis.example:6379/0"
    )

    real_import = builtins.__import__

    def fake_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "redis" or str(name).startswith("redis."):
            raise ModuleNotFoundError(f"No module named '{name}'", name=name)
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", fake_import)

    store = cache.create_cache_store()

    assert isinstance(store, cache.MemoryCacheStore)
    warnings = [
        r
        for r in caplog.records
        if r.name == "pitchside.cache" and r.levelno == logging.WARNING
    ]
    assert len(warnings) == 1
    assert "Paquet redis absent" in caplog.text
    assert "redis://" not in caplog.text
    assert "top-secret-password" not in caplog.text
    assert "redis.example" not in caplog.text
    assert ":6379" not in caplog.text
