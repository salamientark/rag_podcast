"""Tests for the error reporting setup of the MCP server."""

import json
import logging

import pytest
import sentry_sdk

from src.mcp import observability

# Defined away from the code that raises it: an event quotes a few source
# lines around each frame, and the source is not what must stay out.
DATABASE_ERROR = "postgresql://user:PASSWORD-MARKER@db.internal/x"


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


def test_a_logged_tool_error_becomes_an_event_without_its_data() -> None:
    """The real SDK accepts the options, and the event leaks neither locals, logs nor error text."""
    envelopes: list = []
    log = logging.getLogger("tests.sentry_probe")

    def failing_tool(question: str) -> None:
        log.info("question: %s", question)
        try:
            raise ConnectionError(DATABASE_ERROR)
        except ConnectionError as e:
            log.error(f"tool failed: {e}", exc_info=True)

    try:
        assert observability.init_sentry("https://key@o0.ingest.sentry.io/0")
        # Envelopes are kept here instead of being sent: nothing leaves the test.
        sentry_sdk.get_client().transport.capture_envelope = envelopes.append
        failing_tool("QUESTION-MARKER")
        sentry_sdk.flush()
    finally:
        sentry_sdk.init(dsn=None)

    events = [
        item.payload.json
        for envelope in envelopes
        for item in envelope.items
        if item.type == "event"
    ]
    sent = json.dumps(
        [item.payload.json for e in envelopes for item in e.items], default=str
    )
    assert len(events) == 1
    assert events[0]["exception"]["values"][0]["type"] == "ConnectionError"
    assert events[0]["logger"] == "tests.sentry_probe"
    assert "QUESTION-MARKER" not in sent
    assert "PASSWORD-MARKER" not in sent
    assert "db.internal" not in sent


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


def test_init_sentry_defaults_to_the_production_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []
    monkeypatch.setattr(
        observability.sentry_sdk, "init", lambda **kwargs: calls.append(kwargs)
    )

    observability.init_sentry("https://key@sentry.example/1")

    assert calls[0]["environment"] == observability.DEFAULT_ENVIRONMENT
