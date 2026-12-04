"""Tests for the readiness probe of the MCP server, with the stores stubbed."""

import asyncio
import json
import threading
import time
from types import SimpleNamespace

import pytest

from src.mcp import health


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
    with caplog.at_level("ERROR", logger=health.logger.name):
        result = asyncio.run(health.run_checks({"postgres": _boom}, 1.0))

    assert "secret" not in json.dumps(dict(result.checks))
    assert "postgres" in caplog.text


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


def test_checks_run_on_their_own_bounded_thread_pool() -> None:
    names = []

    def record() -> None:
        names.append(threading.current_thread().name)

    asyncio.run(health.run_checks({"postgres": record}, 1.0))

    assert names[0].startswith(health.EXECUTOR_THREAD_PREFIX)
    assert health.EXECUTOR_MAX_WORKERS <= 4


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
