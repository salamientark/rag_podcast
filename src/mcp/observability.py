"""Error reporting for the MCP server.

Tools catch their exceptions and log them (the client only gets a masked
message, see `mask_error_details` in `config.py`). Sentry's logging
integration, which is not on by default, turns every ERROR log record into an
event, so those failures reach someone without anyone reading `fly logs`.
A tool that swallows an error without logging it is invisible in production.

Rules to keep when changing this file or logging in a tool:

- An event carries the exception type and its stack, nothing else.
  `DATA_COLLECTION` turns off what the SDK collects by default; extend it
  when a new SDK version collects something new. `scrub_event` then redacts
  the text of the exception and of the log message.
- Log with arguments (`logger.error("... %s", name)`), never an f-string: a
  message built before the call is redacted whole, since data and wording
  cannot be told apart, and an f-string that also takes arguments would be
  sent as written.
- Tracing is off through `traces_sampler`, not a sample rate: a rate is
  overridden by a `sentry-trace` header any caller can send, and spans (store
  hosts, SQL) do not go through `scrub_event`.
- The readiness probe (`health.py`) sends no event: its route is public and
  probes a failing store every few seconds.
"""

import logging
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

import sentry_sdk
from sentry_sdk.integrations.logging import LoggingIntegration
from sentry_sdk.integrations.modules import ModulesIntegration

DEFAULT_ENVIRONMENT = "production"
REDACTED = "[redacted]"
# Event fields removed whole: free-form extras and tags, and who called which URL.
_DROPPED_KEYS = frozenset({"extra", "tags", "user", "request"})
# Name prefix of the threads that run the readiness checks (`health.py`).
READINESS_THREAD_PREFIX = "readiness-"

# What an event may carry besides the exception and its stack. The SDK
# collects all of this by default; here it would be the questions asked, the
# transcripts returned, the bearer token and the SQL parameters.
DATA_COLLECTION: Mapping[str, Any] = MappingProxyType(
    {
        "user_info": False,
        "cookies": {"mode": "off"},
        "http_headers": {"request": {"mode": "off"}},
        "http_bodies": [],
        "url_query_params": {"mode": "off"},
        "mcp": {"inputs": False, "outputs": False},
        "gen_ai": {"inputs": False, "outputs": False},
        "database_query_data": False,
        # Local variables of each frame: a failing tool holds its question.
        "stack_frame_variables": False,
    }
)

logger = logging.getLogger(__name__)


def _never_trace(sampling_context: Mapping[str, Any]) -> float:
    """Sampling decision for every trace: none, whatever the caller asks."""
    return 0.0


def _from_readiness_check(hint: Mapping[str, Any]) -> bool:
    """Tell whether the event is an error logged from a readiness check thread."""
    record = hint.get("log_record")
    thread_name = getattr(record, "threadName", None)
    return isinstance(thread_name, str) and thread_name.startswith(
        READINESS_THREAD_PREFIX
    )


def _scrub_exception(exception: Mapping[str, Any]) -> dict[str, Any]:
    """Copy the exception chain of an event with the text of each one redacted."""
    values = exception.get("values") or []
    return {
        **exception,
        "values": [
            {**value, "value": REDACTED}
            for value in values
            if isinstance(value, Mapping)
        ],
    }


def scrub_event(
    event: Mapping[str, Any], hint: Mapping[str, Any]
) -> dict[str, Any] | None:
    """Remove from an event the text an error was raised or logged with.

    Database and provider errors quote hosts, connection URLs, SQL and
    sometimes the user's input. What is left tells where the failure is: the
    exception type, the stack, the logger and, for a log call with arguments,
    its template. The text itself stays in the server logs.

    Args:
        event: The event Sentry is about to send.
        hint: What the event was built from; holds the log record, if any.

    Returns:
        A copy of the event without exception text, log arguments, message,
        extras, tags, user or request. None, which drops the event, for an
        error logged by a readiness check.
    """
    if _from_readiness_check(hint):
        return None
    scrubbed = {key: value for key, value in event.items() if key not in _DROPPED_KEYS}
    exception = event.get("exception")
    if isinstance(exception, Mapping) and exception:
        scrubbed["exception"] = _scrub_exception(exception)
    if event.get("message"):
        scrubbed["message"] = REDACTED
    logentry = event.get("logentry")
    if isinstance(logentry, Mapping) and logentry:
        # Without arguments the message was built before the call (an
        # f-string): data and wording cannot be told apart.
        has_template = bool(logentry.get("params"))
        scrubbed["logentry"] = {
            "message": logentry.get("message") if has_template else REDACTED
        }
    return scrubbed


def init_sentry(dsn: str | None, environment: str | None = None) -> bool:
    """Start Sentry error reporting when a DSN is configured.

    Args:
        dsn: Sentry DSN, usually `SENTRY_DSN`. None or blank disables reporting.
        environment: Environment tag, usually `SENTRY_ENVIRONMENT`.

    Returns:
        True if the SDK was started, False if reporting is disabled.
    """
    if not dsn or not dsn.strip():
        logger.info("SENTRY_DSN is not set: error reporting is disabled")
        return False
    sentry_sdk.init(
        dsn=dsn.strip(),
        environment=environment or DEFAULT_ENVIRONMENT,
        data_collection=dict(DATA_COLLECTION),
        # ERROR log records become events: that is how a tool failure, caught
        # and logged by the tool, gets reported. Nothing else from the logs
        # is sent (no Sentry logs, no breadcrumbs): ask_podcast logs the
        # start of each question at INFO.
        integrations=[
            LoggingIntegration(
                level=None, event_level=logging.ERROR, breadcrumb_level=None
            )
        ],
        max_breadcrumbs=0,
        before_send=scrub_event,
        # The list of installed packages is not needed to read a stack.
        disabled_integrations=[ModulesIntegration()],
        # Errors only, no tracing. A sample rate is not enough: a request
        # carrying a sampled `sentry-trace` header overrides it, and spans do
        # not go through `before_send`. The sampler has the last word.
        traces_sampler=_never_trace,
        # No trace or baggage header on the requests the server makes.
        trace_propagation_targets=[],
    )
    logger.info("Sentry error reporting enabled")
    return True
