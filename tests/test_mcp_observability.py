"""Tests for the error reporting setup of the MCP server."""

import json
import logging
from collections.abc import Iterator

import pytest
import sentry_sdk
from sentry_sdk.integrations.logging import LoggingIntegration
from starlette.testclient import TestClient

from src.mcp import config, health, observability

# Defined away from the code that raises it: an event quotes a few source
# lines around each frame, and the source is not what must stay out.
DATABASE_ERROR = "postgresql://user:PASSWORD-MARKER@db.internal/x"
QUESTION = "QUESTION-MARKER"


@pytest.fixture
def sentry_envelopes() -> Iterator[list]:
    """Start the real SDK and collect what it would send; nothing leaves the test."""
    envelopes: list = []
    try:
        assert observability.init_sentry("https://key@o0.ingest.sentry.io/0")
        sentry_sdk.get_client().transport.capture_envelope = envelopes.append
        yield envelopes
    finally:
        sentry_sdk.init(dsn=None)


def _sent(envelopes: list) -> str:
    """Everything in the envelopes, as one searchable string."""
    return json.dumps(
        [
            item.payload.json or str(item.payload.bytes)
            for envelope in envelopes
            for item in envelope.items
        ],
        default=str,
    )


@pytest.mark.parametrize("dsn", [None, "", "   "])
def test_init_sentry_does_nothing_without_a_dsn(
    monkeypatch: pytest.MonkeyPatch, dsn: str | None
) -> None:
    calls = []
    monkeypatch.setattr(
        observability.sentry_sdk, "init", lambda **kwargs: calls.append(kwargs)
    )

    assert observability.init_sentry(dsn) is False
    assert calls == []


def test_init_sentry_starts_the_sdk_with_data_collection_locked_down(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []
    monkeypatch.setattr(
        observability.sentry_sdk, "init", lambda **kwargs: calls.append(kwargs)
    )

    started = observability.init_sentry("https://key@sentry.example/1", "staging")

    assert started is True
    assert calls[0]["dsn"] == "https://key@sentry.example/1"
    assert calls[0]["environment"] == "staging"
    assert calls[0]["data_collection"] == dict(observability.DATA_COLLECTION)
    assert calls[0]["max_breadcrumbs"] == 0
    assert calls[0]["before_send"] is observability.scrub_event
    assert calls[0]["traces_sampler"]({}) == 0.0
    assert calls[0]["trace_propagation_targets"] == []
    (logging_integration,) = calls[0]["integrations"]
    assert isinstance(logging_integration, LoggingIntegration)


def test_a_logged_tool_error_becomes_an_event_without_its_data(
    sentry_envelopes: list,
) -> None:
    """The real SDK accepts the options, and the event leaks neither locals, logs nor error text."""
    log = logging.getLogger("tests.sentry_probe")

    def failing_tool(question: str) -> None:
        log.info("question: %s", question)
        try:
            raise ConnectionError(DATABASE_ERROR)
        except ConnectionError as e:
            log.error(f"tool failed: {e}", exc_info=True)

    failing_tool(QUESTION)
    sentry_sdk.flush()

    events = [
        item.payload.json
        for envelope in sentry_envelopes
        for item in envelope.items
        if item.type == "event"
    ]
    sent = _sent(sentry_envelopes)
    assert len(events) == 1
    assert events[0]["exception"]["values"][0]["type"] == "ConnectionError"
    assert events[0]["logger"] == "tests.sentry_probe"
    assert "modules" not in events[0]
    assert "QUESTION-MARKER" not in sent
    assert "PASSWORD-MARKER" not in sent
    assert "db.internal" not in sent


def test_a_caller_cannot_switch_tracing_on_with_a_sentry_trace_header(
    sentry_envelopes: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A sampled `sentry-trace` header would otherwise override the sample rate.

    Spans do not go through `before_send`: they would carry the hosts of the
    stores and the SQL, on a route anyone can call.
    """

    async def probe() -> health.Readiness:
        return health.Readiness(ready=True, checks={})

    monkeypatch.setattr(health, "_probe", probe)

    with TestClient(config.mcp.http_app(transport="sse")) as client:
        response = client.get(
            health.READY_PATH,
            headers={
                "sentry-trace": f"{'7' * 32}-{'1' * 16}-1",
                "baggage": (
                    f"sentry-trace_id={'7' * 32},sentry-sample_rate=1,"
                    "sentry-sampled=true,sentry-sample_rand=0.5"
                ),
            },
        )
    sentry_sdk.flush()

    assert response.status_code == 200
    kinds = {item.type for envelope in sentry_envelopes for item in envelope.items}
    assert kinds.isdisjoint({"span", "transaction"})


def test_scrub_event_redacts_exception_text_and_keeps_the_type() -> None:
    event = {
        "level": "error",
        "exception": {
            "values": [{"type": "OperationalError", "value": "host db.internal"}]
        },
    }

    scrubbed = observability.scrub_event(event, {})

    assert scrubbed["exception"]["values"] == [
        {"type": "OperationalError", "value": observability.REDACTED}
    ]
    assert scrubbed["level"] == "error"
    # The event it was given is left as it was.
    assert event["exception"]["values"][0]["value"] == "host db.internal"


def test_scrub_event_keeps_a_log_template_and_drops_its_arguments() -> None:
    event = {
        "logentry": {
            "message": "Readiness check '%s' failed",
            "formatted": "Readiness check 'postgres' failed",
            "params": ["postgres"],
        }
    }

    scrubbed = observability.scrub_event(event, {})

    assert scrubbed["logentry"] == {"message": "Readiness check '%s' failed"}


def test_scrub_event_redacts_a_log_message_built_before_logging() -> None:
    """An f-string message has no template: its data cannot be told apart."""
    event = {
        "logentry": {
            "message": "query failed: postgresql://u:p@host/db",
            "formatted": "query failed: postgresql://u:p@host/db",
            "params": [],
        },
        "extra": {"sys.argv": ["--token", "abc"]},
    }

    scrubbed = observability.scrub_event(event, {})

    assert scrubbed["logentry"] == {"message": observability.REDACTED}
    assert "extra" not in scrubbed


def test_scrub_event_drops_what_identifies_the_caller() -> None:
    event = {
        "level": "error",
        "user": {"id": "someone"},
        "request": {"url": "https://rag.example/sse", "headers": {}},
    }

    assert observability.scrub_event(event, {}) == {"level": "error"}


def test_init_sentry_defaults_to_the_production_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []
    monkeypatch.setattr(
        observability.sentry_sdk, "init", lambda **kwargs: calls.append(kwargs)
    )

    observability.init_sentry("https://key@sentry.example/1")

    assert calls[0]["environment"] == observability.DEFAULT_ENVIRONMENT
