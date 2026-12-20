"""Tests for the readiness probe of the MCP server, with the stores stubbed."""

import asyncio
import gc
import json
import threading
import time
from types import SimpleNamespace

import pytest

from src.mcp import health


@pytest.fixture(autouse=True)
def _no_check_left_running(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test starts with no check remembered as running from another test."""
    monkeypatch.setattr(health, "_finished", {})


def _ok() -> None:
    return None


def _boom() -> None:
    raise ConnectionError("postgresql://user:secret@db.internal:5432/prod refused")


def test_run_checks_is_ready_when_every_check_passes() -> None:
    result = asyncio.run(health.run_checks({"postgres": _ok, "qdrant": _ok}, 1.0))

    assert result.ready is True
    assert result.checks == {"postgres": "ok", "qdrant": "ok"}


def test_run_checks_reports_the_failing_check_only() -> None:
    result = asyncio.run(health.run_checks({"postgres": _boom, "qdrant": _ok}, 1.0))

    assert result.ready is False
    assert result.checks == {"postgres": "error", "qdrant": "ok"}


def test_run_checks_fails_a_check_that_outlasts_the_timeout() -> None:
    def slow() -> None:
        time.sleep(0.5)

    result = asyncio.run(health.run_checks({"qdrant": slow}, 0.05))

    assert result.ready is False
    assert result.checks == {"qdrant": "error"}


def test_run_checks_logs_the_error_and_keeps_it_out_of_the_result(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level("WARNING", logger=health.logger.name):
        result = asyncio.run(health.run_checks({"postgres": _boom}, 1.0))

    assert "db.internal" in caplog.text
    assert "db.internal" not in repr(result)


def test_a_failed_check_is_logged_below_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """ERROR records become Sentry events, and anyone can call the route."""
    with caplog.at_level("DEBUG", logger=health.logger.name):
        asyncio.run(health.run_checks({"postgres": _boom}, 1.0))

    assert [record.levelname for record in caplog.records] == ["WARNING"]


def test_cached_probe_reuses_a_result_inside_the_ttl() -> None:
    calls = []
    now = [100.0]

    async def probe() -> health.Readiness:
        calls.append(1)
        return health.Readiness(ready=True, checks={"postgres": "ok"})

    cached = health.cached_probe(probe, ttl=30.0, clock=lambda: now[0])

    async def scenario() -> None:
        await cached()
        now[0] = 129.0
        await cached()
        assert len(calls) == 1
        now[0] = 131.0
        await cached()
        assert len(calls) == 2

    asyncio.run(scenario())


def test_cached_probe_runs_once_for_concurrent_callers() -> None:
    calls = []

    async def probe() -> health.Readiness:
        calls.append(1)
        await asyncio.sleep(0.01)
        return health.Readiness(ready=True, checks={})

    cached = health.cached_probe(probe, ttl=30.0)

    async def scenario() -> None:
        await asyncio.gather(cached(), cached(), cached())

    asyncio.run(scenario())
    assert len(calls) == 1


def test_cached_probe_keeps_the_result_of_a_probe_its_caller_abandoned() -> None:
    calls = []

    async def probe() -> health.Readiness:
        calls.append(1)
        await asyncio.sleep(0.02)
        return health.Readiness(ready=True, checks={})

    cached = health.cached_probe(probe, ttl=30.0)

    async def scenario() -> None:
        abandoned = asyncio.ensure_future(cached())
        await asyncio.sleep(0)
        abandoned.cancel()
        await asyncio.gather(abandoned, return_exceptions=True)
        await cached()
        await cached()

    asyncio.run(scenario())
    assert len(calls) == 1


def test_cached_probe_retries_a_failure_sooner_than_a_success() -> None:
    calls = []
    now = [100.0]

    async def probe() -> health.Readiness:
        calls.append(1)
        return health.Readiness(ready=False, checks={"qdrant": "error"})

    cached = health.cached_probe(probe, ttl=30.0, failure_ttl=5.0, clock=lambda: now[0])

    async def scenario() -> None:
        await cached()
        now[0] = 104.0
        await cached()
        assert len(calls) == 1
        now[0] = 106.0
        await cached()
        assert len(calls) == 2

    asyncio.run(scenario())


def test_cached_probe_retrieves_the_error_of_a_probe_nobody_waited_for() -> None:
    """Otherwise asyncio logs "Task exception was never retrieved"."""
    unhandled = []

    async def probe() -> health.Readiness:
        await asyncio.sleep(0.01)
        raise RuntimeError("probe broke")

    cached = health.cached_probe(probe, ttl=30.0)

    async def scenario() -> None:
        asyncio.get_running_loop().set_exception_handler(
            lambda loop, context: unhandled.append(context)
        )
        abandoned = asyncio.ensure_future(cached())
        await asyncio.sleep(0)
        abandoned.cancel()
        await asyncio.gather(abandoned, return_exceptions=True)
        await asyncio.sleep(0.03)
        gc.collect()
        await asyncio.sleep(0)

    asyncio.run(scenario())
    assert unhandled == []


def test_a_hung_check_runs_on_a_daemon_thread_and_blocks_only_itself() -> None:
    release = threading.Event()
    started = []

    def hung() -> None:
        started.append(threading.current_thread())
        release.wait(5)

    async def scenario() -> tuple[health.Readiness, health.Readiness]:
        first = await health.run_checks({"qdrant": hung, "postgres": _ok}, 0.05)
        # The qdrant thread is still stuck: the next probe must not start
        # another one, and must still run the postgres check.
        second = await health.run_checks({"qdrant": hung, "postgres": _ok}, 0.05)
        return first, second

    try:
        first, second = asyncio.run(scenario())
    finally:
        release.set()

    assert first.checks == {"qdrant": "error", "postgres": "ok"}
    assert second.checks == {"qdrant": "error", "postgres": "ok"}
    assert len(started) == 1
    # A daemon thread is not joined at exit: a stuck check cannot hold the
    # process past Fly's kill timeout when the machine stops.
    assert started[0].daemon is True
    assert started[0].name == "readiness-qdrant"


def test_a_check_runs_again_once_its_earlier_run_has_finished(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The thread of a finished check may still be alive when its result lands.

    The result is handed to the event loop before the thread exits, so a
    probe that follows at once used to find the thread alive and report the
    check as stuck. The threads here outlive their check on purpose.
    """
    release = threading.Event()

    class LingeringThread(threading.Thread):
        def run(self) -> None:
            super().run()
            release.wait(5)

    monkeypatch.setattr(health.threading, "Thread", LingeringThread)

    async def scenario() -> health.Readiness:
        await health.run_checks({"postgres": _ok}, 1.0)
        return await health.run_checks({"postgres": _ok}, 1.0)

    try:
        result = asyncio.run(scenario())
    finally:
        release.set()

    assert result.checks == {"postgres": "ok"}


def test_probe_stores_checks_postgres_and_the_configured_qdrant_collection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = {}
    monkeypatch.setattr(health, "check_postgres", lambda: seen.update(postgres=True))
    monkeypatch.setattr(
        health,
        "check_qdrant",
        lambda url, api_key, collection: seen.update(qdrant=(url, api_key, collection)),
    )
    stores = SimpleNamespace(
        qdrant_url="http://qdrant.test", qdrant_api_key="key", collection_name="eps"
    )
    monkeypatch.setattr(health, "config", stores)

    result = asyncio.run(health._probe_stores())

    assert result == health.Readiness(
        ready=True, checks={"postgres": "ok", "qdrant": "ok"}
    )
    assert seen == {"postgres": True, "qdrant": ("http://qdrant.test", "key", "eps")}


def test_the_readiness_route_is_registered_on_the_server() -> None:
    from src.mcp import config

    paths = [route.path for route in config.mcp._get_additional_http_routes()]

    assert health.READY_PATH in paths
    assert config.HEALTH_PATH in paths


def test_check_postgres_runs_a_query(memory_db) -> None:
    health.check_postgres()


def test_check_qdrant_raises_when_the_collection_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed = []
    client = SimpleNamespace(
        collection_exists=lambda name: False, close=lambda: closed.append(1)
    )
    monkeypatch.setattr(health, "QdrantClient", lambda **kwargs: client)

    with pytest.raises(LookupError):
        health.check_qdrant("http://qdrant.test", None, "episodes")
    assert closed == [1]


def test_check_qdrant_passes_when_the_collection_exists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen = {}

    def factory(**kwargs):
        seen.update(kwargs)
        return SimpleNamespace(
            collection_exists=lambda name: name == "episodes", close=lambda: None
        )

    monkeypatch.setattr(health, "QdrantClient", factory)

    health.check_qdrant("http://qdrant.test", "key", "episodes")

    assert seen["url"] == "http://qdrant.test"
    assert seen["api_key"] == "key"
    assert seen["timeout"] > 0
    # The version check is a second request, made with a timeout of its own.
    assert seen["check_compatibility"] is False


@pytest.mark.parametrize(
    ("ready", "status_code", "status"),
    [(True, 200, "ok"), (False, 503, "unavailable")],
)
def test_readiness_route_maps_the_result_to_a_status_code(
    monkeypatch: pytest.MonkeyPatch, ready: bool, status_code: int, status: str
) -> None:
    checks = {"postgres": "ok", "qdrant": "ok" if ready else "error"}

    async def probe() -> health.Readiness:
        return health.Readiness(ready=ready, checks=checks)

    monkeypatch.setattr(health, "_probe", probe)

    response = asyncio.run(health.readiness_check(None))

    assert response.status_code == status_code
    assert json.loads(response.body) == {"status": status, "checks": checks}
