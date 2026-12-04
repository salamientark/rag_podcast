"""Readiness probe of the MCP server: are Postgres and Qdrant reachable?

`GET /health` (in `config.py`) only says the process is up; Fly uses it to
route traffic and it must stay cheap. `GET /health/ready` asks the stores, and
is what the monitoring workflows call.

The route is unauthenticated, so its answer names the checks and nothing else
(the error text, which carries hosts, goes to the logs), and the result is
cached: a caller cannot use it to load the stores.

The checks block, so they run in threads. A check that hangs past its timeout
keeps its thread; they get a small pool of their own, so that hung checks can
only delay later probes and never use up the default pool of the event loop.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from qdrant_client import QdrantClient
from sqlalchemy import text
from starlette.requests import Request
from starlette.responses import JSONResponse

from src.db import get_db_session

from .config import config, mcp

READY_PATH = "/health/ready"
CHECK_TIMEOUT_SECONDS = 5.0
CACHE_SECONDS = 30.0
# A failure is retried sooner: the deploy and monitor workflows retry every
# 15 s and must get a fresh probe, not the failure they just read.
FAILURE_CACHE_SECONDS = 5.0
EXECUTOR_MAX_WORKERS = 2
EXECUTOR_THREAD_PREFIX = "readiness"
STATUS_OK = "ok"
STATUS_ERROR = "error"

logger = logging.getLogger(__name__)

Check = Callable[[], None]

_executor = ThreadPoolExecutor(
    max_workers=EXECUTOR_MAX_WORKERS, thread_name_prefix=EXECUTOR_THREAD_PREFIX
)


@dataclass(frozen=True)
class Readiness:
    """Outcome of one probe: overall verdict and the status of each check."""

    ready: bool
    checks: Mapping[str, str]


def check_postgres() -> None:
    """Run a trivial query on Postgres.

    Raises:
        sqlalchemy.exc.SQLAlchemyError: If the database cannot be reached.
    """
    with get_db_session() as session:
        session.execute(text("SELECT 1"))


def check_qdrant(url: str | None, api_key: str | None, collection: str | None) -> None:
    """Check that Qdrant answers and holds the collection the server queries.

    Args:
        url: Qdrant URL.
        api_key: Qdrant API key, None for a local Qdrant.
        collection: Name of the collection.

    Raises:
        LookupError: If Qdrant answers but the collection does not exist.
        Exception: Whatever the client raises when Qdrant is unreachable.
    """
    client = QdrantClient(url=url, api_key=api_key, timeout=CHECK_TIMEOUT_SECONDS)
    try:
        if not client.collection_exists(collection):
            raise LookupError(f"Qdrant collection '{collection}' does not exist")
    finally:
        client.close()


async def _run_check(name: str, check: Check, timeout: float) -> str:
    """Run one blocking check in a thread and turn its outcome into a status.

    The timeout counts the wait for a free thread: with every thread held by a
    hung check, the next one fails after `timeout` without starting.
    """
    loop = asyncio.get_running_loop()
    try:
        await asyncio.wait_for(loop.run_in_executor(_executor, check), timeout)
    except Exception:
        logger.error("Readiness check '%s' failed", name, exc_info=True)
        return STATUS_ERROR
    return STATUS_OK


async def run_checks(checks: Mapping[str, Check], timeout: float) -> Readiness:
    """Run the checks concurrently.

    A check fails when it raises or outlasts `timeout`. The error is logged
    and never returned.

    Args:
        checks: Blocking callables by name; each raises on failure.
        timeout: Seconds allowed to each check.

    Returns:
        The status of every check, and whether all of them passed.
    """
    statuses = await asyncio.gather(
        *(_run_check(name, check, timeout) for name, check in checks.items())
    )
    results = dict(zip(checks, statuses, strict=True))
    return Readiness(
        ready=all(status == STATUS_OK for status in statuses), checks=results
    )


def cached_probe(
    probe: Callable[[], Awaitable[Readiness]],
    ttl: float,
    failure_ttl: float | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> Callable[[], Awaitable[Readiness]]:
    """Wrap a probe so that it runs at most once per `ttl` seconds.

    Callers that arrive while a probe is running wait for its result. The
    probe runs as its own task: a caller that goes away (a client that drops
    the connection) does not cancel it, and its result is still cached.

    Args:
        probe: The probe to run.
        ttl: Seconds a passing result is reused.
        failure_ttl: Seconds a failing result is reused. Defaults to `ttl`.
        clock: Monotonic time source, replaceable in tests.

    Returns:
        A coroutine function with the same result as `probe`.
    """
    failing_ttl = ttl if failure_ttl is None else failure_ttl
    last: list[tuple[float, Readiness]] = []
    running: list[asyncio.Task[Readiness]] = []

    async def run() -> Readiness:
        try:
            result = await probe()
            last[:] = [(clock(), result)]
            return result
        finally:
            running.clear()

    async def cached() -> Readiness:
        if last:
            stored_at, result = last[0]
            if clock() - stored_at < (ttl if result.ready else failing_ttl):
                return result
        if not running:
            running.append(asyncio.ensure_future(run()))
        return await asyncio.shield(running[0])

    return cached


async def _probe_stores() -> Readiness:
    """Probe the stores the MCP tools read."""
    return await run_checks(
        {
            "postgres": check_postgres,
            "qdrant": lambda: check_qdrant(
                config.qdrant_url, config.qdrant_api_key, config.collection_name
            ),
        },
        CHECK_TIMEOUT_SECONDS,
    )


_probe = cached_probe(
    _probe_stores, ttl=CACHE_SECONDS, failure_ttl=FAILURE_CACHE_SECONDS
)


@mcp.custom_route(READY_PATH, methods=["GET"])
async def readiness_check(request: Request) -> JSONResponse:
    """Answer 200 when Postgres and Qdrant are reachable, 503 otherwise."""
    result = await _probe()
    return JSONResponse(
        {
            "status": STATUS_OK if result.ready else "unavailable",
            "checks": dict(result.checks),
        },
        status_code=200 if result.ready else 503,
    )
