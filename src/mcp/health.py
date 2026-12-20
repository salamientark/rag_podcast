"""Readiness probe of the MCP server: are Postgres and Qdrant reachable?

`GET /health` (in `config.py`) only says the process is up; Fly uses it to
route traffic and it must stay cheap. `GET /health/ready` asks the stores, and
is what the monitoring workflows call.

The route is unauthenticated, so its answer names the checks and nothing else
(the error text, which carries hosts, goes to the logs), and the result is
cached: a caller cannot use it to load the stores.

The checks block, so each runs in a thread of its own. A check that hangs
past its timeout keeps its thread, and is not started again until it ends: a
hung store costs one thread, is the only check reported in error, and never
takes a thread from the event loop's default pool. The threads are daemons,
so a hung check does not hold the process when the machine stops.

A failed check is logged at WARNING, not ERROR: ERROR records become Sentry
events (`observability.py`), and anyone can make this route probe a store
that is down every few seconds. The alert for a store that is down is the
monitor workflow. Errors the stores' own code logs from a check thread are
dropped by `scrub_event`, which knows the threads by `READINESS_THREAD_PREFIX`.

Keep these properties when adding a check: no error text in the answer, the
cache in front of every check, one daemon thread at most per check, nothing
logged at ERROR.
"""

import asyncio
import logging
import threading
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from qdrant_client import QdrantClient
from sqlalchemy import text
from starlette.requests import Request
from starlette.responses import JSONResponse

from src.db import get_db_session

from .config import config, mcp
from .observability import READINESS_THREAD_PREFIX

READY_PATH = "/health/ready"
CHECK_TIMEOUT_SECONDS = 5.0
CACHE_SECONDS = 30.0
# A failure is retried sooner: the deploy and monitor workflows retry every
# 15 s and must get a fresh probe, not the failure they just read.
FAILURE_CACHE_SECONDS = 5.0
STATUS_OK = "ok"
STATUS_ERROR = "error"

logger = logging.getLogger(__name__)

Check = Callable[[], None]

# Set when the last run of each check ended, by check name. The thread itself
# is no evidence: it is still alive when it hands its result to the event loop.
_finished: dict[str, threading.Event] = {}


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
    # check_compatibility: the client would otherwise ask the server for its
    # version first, a second request with a timeout of its own.
    client = QdrantClient(
        url=url,
        api_key=api_key,
        timeout=CHECK_TIMEOUT_SECONDS,
        check_compatibility=False,
    )
    try:
        if not client.collection_exists(collection):
            raise LookupError(f"Qdrant collection '{collection}' does not exist")
    finally:
        client.close()


def _settle(future: asyncio.Future[None], error: BaseException | None) -> None:
    """Give a check's outcome to its future, unless the timeout came first."""
    if future.done():
        return
    if error is None:
        future.set_result(None)
    else:
        future.set_exception(error)


def _start_check(name: str, check: Check) -> asyncio.Future[None]:
    """Run a blocking check in a daemon thread.

    Args:
        name: Name of the check, used for the thread name.
        check: The blocking callable.

    Returns:
        A future of the running loop that ends when the check does, with its
        exception if it raised.
    """
    loop = asyncio.get_running_loop()
    future: asyncio.Future[None] = loop.create_future()
    finished = threading.Event()

    def work() -> None:
        error: BaseException | None = None
        try:
            check()
        except Exception as e:
            error = e
        finally:
            finished.set()
        try:
            loop.call_soon_threadsafe(_settle, future, error)
        except RuntimeError:
            # The loop closed while the check was running: nobody is waiting.
            pass

    thread = threading.Thread(
        target=work, name=f"{READINESS_THREAD_PREFIX}{name}", daemon=True
    )
    _finished[name] = finished
    thread.start()
    return future


async def _run_check(name: str, check: Check, timeout: float) -> str:
    """Run one blocking check and turn its outcome into a status.

    A check whose earlier run is still going is reported in error without
    being started again.
    """
    earlier = _finished.get(name)
    if earlier is not None and not earlier.is_set():
        logger.warning(
            "Readiness check '%s' is still running from an earlier probe", name
        )
        return STATUS_ERROR
    try:
        await asyncio.wait_for(_start_check(name, check), timeout)
    except Exception:
        logger.warning("Readiness check '%s' failed", name, exc_info=True)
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
            task = asyncio.ensure_future(run())
            # Every caller may have gone by the time the probe ends: its
            # error is read here so that asyncio does not report it as lost.
            task.add_done_callback(lambda t: t.cancelled() or t.exception())
            running.append(task)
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
