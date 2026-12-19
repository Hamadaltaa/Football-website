import asyncio
import logging
from contextlib import AsyncExitStack
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import (
    Metrics,
    TTLCache,
    _log_purge_task_result,
    _shielded_http_close,
    localized_status_label,
    purge_loop,
    stop_background_task,
)


@pytest.mark.asyncio
async def test_stop_background_task_completes_after_cancel():
    async def worker():
        await asyncio.Event().wait()

    task = asyncio.create_task(worker())
    assert await stop_background_task(task, timeout=1) is True
    assert task.cancelled()


@pytest.mark.asyncio
async def test_stop_background_task_timeout_keeps_task_tracked():
    started, release = asyncio.Event(), asyncio.Event()

    async def stubborn_worker():
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await release.wait()

    task = asyncio.create_task(stubborn_worker())
    await started.wait()
    assert await stop_background_task(task, timeout=0.01) is False
    assert not task.done()
    release.set()
    await asyncio.wait_for(task, timeout=1)
    assert task.done()


@pytest.mark.asyncio
async def test_purge_loop_propagates_cancellation():
    task = asyncio.create_task(purge_loop(TTLCache(), interval=3600))
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.asyncio
async def test_purge_loop_stops_after_bounded_failures():
    cache = TTLCache()
    calls = 0

    async def broken_purge():
        nonlocal calls
        calls += 1
        raise RuntimeError("purge failure")

    cache.purge_expired = broken_purge
    with pytest.raises(RuntimeError, match="purge failure"):
        await purge_loop(cache, interval=0, max_failures=2)
    assert calls == 2


def test_purge_done_callback_logs_premature_failure(caplog):
    async def broken():
        raise RuntimeError("unexpected worker crash")

    async def run():
        task = asyncio.create_task(broken())
        await asyncio.sleep(0)
        _log_purge_task_result(task, SimpleNamespace(state=SimpleNamespace(shutting_down=False)))

    with caplog.at_level(logging.ERROR):
        asyncio.run(run())
    assert "purge_loop s'est arrêtée avec une exception" in caplog.text


@pytest.mark.asyncio
async def test_http_client_close_is_shielded():
    started, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()

    class FakeClient:
        async def aclose(self):
            started.set()
            await release.wait()
            finished.set()

    caller = asyncio.create_task(_shielded_http_close(FakeClient()))
    await started.wait()
    caller.cancel()
    await asyncio.sleep(0)
    assert not finished.is_set()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await caller
    assert finished.is_set()


@pytest.mark.asyncio
async def test_cache_stale_window_is_bounded():
    cache = TTLCache()
    await cache.set("x", {"ok": True}, ttl=0, stale_ttl=0.05)
    assert await cache.get("x") is None
    assert await cache.get_stale("x") == {"ok": True}
    await asyncio.sleep(0.06)
    assert await cache.get_stale("x") is None


def test_status_labels_follow_language():
    assert localized_status_label("FT", "fr") == "Terminé"
    assert localized_status_label("FT", "en") == "Full-time"
    assert localized_status_label("FT", "ar") == "انتهت"


def test_cancelled_and_abandoned_arabic_labels_are_distinct():
    cancelled_ar = localized_status_label("CANCELLED", "ar")
    abandoned_ar = localized_status_label("ABANDONED", "ar")

    assert cancelled_ar != abandoned_ar, (
        "CANCELLED et ABANDONED doivent avoir deux libellés arabes distincts "
        f"(obtenu: {cancelled_ar!r} pour les deux)"
    )
    assert cancelled_ar == "ملغاة"
    assert abandoned_ar == "متوقفة"

    # Les codes courts football-data.org doivent réutiliser les mêmes libellés.
    assert localized_status_label("CANC", "ar") == cancelled_ar
    assert localized_status_label("ABD", "ar") == abandoned_ar


@pytest.mark.parametrize(
    ("status", "expected_ar"),
    [
        ("CANCELLED", "ملغاة"),
        ("CANC", "ملغاة"),
        ("ABANDONED", "متوقفة"),
        ("ABD", "متوقفة"),
        ("POSTPONED", "مؤجلة"),
        ("PST", "مؤجلة"),
        ("SUSPENDED", "معلقة"),
        ("SUSP", "معلقة"),
        ("INTERRUPTED", "متوقفة مؤقتاً"),
        ("INT", "متوقفة مؤقتاً"),
        ("FINISHED", "انتهت"),
        ("FT", "انتهت"),
    ],
)
def test_lifecycle_status_arabic_labels(status, expected_ar):
    assert localized_status_label(status, "ar") == expected_ar


SHORT_STATUS_CODES = [
    "NS", "1H", "HT", "2H", "ET", "BT", "P", "FT",
    "AET", "PEN", "PST", "CANC", "ABD", "AWD", "WO", "SUSP", "INT", "LIVE",
]


@pytest.mark.parametrize("lang", ["fr", "en", "ar"])
@pytest.mark.parametrize("status", SHORT_STATUS_CODES)
def test_short_status_codes_are_translated(status, lang):
    label = localized_status_label(status, lang)

    assert label, f"{status}/{lang} ne doit pas renvoyer un libellé vide"
    assert label.strip(), f"{status}/{lang} ne doit pas renvoyer un libellé vide"
    assert label != status, (
        f"le code court {status!r} n'est pas traduit en {lang!r} "
        f"(libellé renvoyé: {label!r})"
    )


@pytest.mark.asyncio
async def test_metrics_increment_is_atomic():
    metrics = Metrics()
    await asyncio.gather(*(metrics.increment("cache_hits") for _ in range(1000)))
    assert (await metrics.snapshot())["cache_hits"] == 1000


@pytest.mark.asyncio
async def test_deferred_resource_cleanup_waits_for_worker():
    from main import _close_resources_after_task

    release, closed = asyncio.Event(), asyncio.Event()

    async def stubborn_worker():
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await release.wait()

    worker = asyncio.create_task(stubborn_worker())
    await asyncio.sleep(0)
    worker.cancel()
    stack = AsyncExitStack()
    await stack.__aenter__()

    async def mark_closed():
        closed.set()

    stack.push_async_callback(mark_closed)
    cleanup = asyncio.create_task(_close_resources_after_task(worker, stack))
    await asyncio.sleep(0.01)
    assert not closed.is_set()
    release.set()
    await cleanup
    assert closed.is_set()


@pytest.mark.asyncio
async def test_deferred_cleanup_closes_resources_only_after_worker_finishes():
    from main import _close_resources_after_task

    release, closed = asyncio.Event(), asyncio.Event()

    async def worker():
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await release.wait()

    task = asyncio.create_task(worker())
    await asyncio.sleep(0)
    task.cancel()
    stack = AsyncExitStack()
    await stack.__aenter__()

    async def mark_closed():
        closed.set()

    stack.push_async_callback(mark_closed)
    cleanup = asyncio.create_task(_close_resources_after_task(task, stack))
    await asyncio.sleep(0.01)
    assert not closed.is_set()
    release.set()
    await asyncio.wait_for(cleanup, timeout=1)
    assert closed.is_set()
