"""Tests for the error reporting setup of the MCP server."""

import json
import logging

import pytest
import sentry_sdk

from src.mcp import observability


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


def test_a_logged_tool_error_becomes_an_event_without_the_question() -> None:
    """The real SDK accepts the options, and the event leaks neither locals nor logs."""
    envelopes: list = []
    log = logging.getLogger("tests.sentry_probe")

    def failing_tool(question: str) -> None:
        log.info("question: %s", question)
        try:
            raise RuntimeError("store unreachable")
        except RuntimeError:
            log.error("tool failed", exc_info=True)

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
    assert "store unreachable" in json.dumps(events[0], default=str)
    assert "QUESTION-MARKER" not in sent


def test_init_sentry_defaults_to_the_production_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []
    monkeypatch.setattr(
        observability.sentry_sdk, "init", lambda **kwargs: calls.append(kwargs)
    )

    observability.init_sentry("https://key@sentry.example/1")

    assert calls[0]["environment"] == observability.DEFAULT_ENVIRONMENT
