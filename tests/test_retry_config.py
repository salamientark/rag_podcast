"""Tests for the provider retry budget and its wiring into each SDK client."""

from typing import Any

import pytest

from src import retry_config
from src.embedder import embed
from src.llm import openai as llm_openai
from src.transcription import gemini_transcript

ENV_VAR = "PROVIDER_MAX_ATTEMPTS"


class _Recorder:
    """Stand-in for an SDK client class: records how it was constructed."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.args = args
        self.kwargs = kwargs


@pytest.fixture(autouse=True)
def _no_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep a developer's local .env from leaking into the tests."""
    monkeypatch.setattr(retry_config, "load_dotenv", lambda: False)
    monkeypatch.setattr(gemini_transcript, "load_dotenv", lambda: False)
    monkeypatch.setattr(embed, "load_dotenv", lambda: False)
    # The OpenAI helpers refuse to build a client unless a .env file was found.
    monkeypatch.setattr(llm_openai, "load_dotenv", lambda: True)


def test_default_used_when_env_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENV_VAR, raising=False)
    assert retry_config.get_provider_max_attempts() == 5


def test_env_is_read_at_call_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, "2")
    assert retry_config.get_provider_max_attempts() == 2

    monkeypatch.setenv(ENV_VAR, "7")
    assert retry_config.get_provider_max_attempts() == 7


@pytest.mark.parametrize("value", ["", "   ", "\t\n"])
def test_blank_env_falls_back_to_default(
    value: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV_VAR, value)
    assert retry_config.get_provider_max_attempts() == (
        retry_config.DEFAULT_PROVIDER_MAX_ATTEMPTS
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1", 1), ("10", 10), (" 3 ", 3), ("+3", 3), ("05", 5)],
)
def test_valid_value_is_accepted(
    value: str, expected: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bounds are inclusive; 1 means a single attempt, so no retry."""
    monkeypatch.setenv(ENV_VAR, value)
    assert retry_config.get_provider_max_attempts() == expected


@pytest.mark.parametrize("value", ["0", "-1", "-2", "many", "2.5", "5.0", "1000"])
def test_invalid_value_is_rejected(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, value)
    with pytest.raises(ValueError, match=ENV_VAR):
        retry_config.get_provider_max_attempts()


def test_error_names_the_variable_the_range_and_the_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(ENV_VAR, "11")
    with pytest.raises(ValueError, match=rf"{ENV_VAR}.*1 and 10.*'11'"):
        retry_config.get_provider_max_attempts()


@pytest.mark.parametrize(
    "build_client",
    [
        gemini_transcript.get_gemini_client,
        embed.get_voyage_client,
        llm_openai.init_llm_openai,
        llm_openai.init_llm_openai_async,
    ],
)
def test_invalid_budget_stops_client_creation(
    build_client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A bad value must name the variable, not degrade into a missing client."""
    monkeypatch.setenv(ENV_VAR, "many")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    with pytest.raises(ValueError, match=ENV_VAR):
        build_client()


@pytest.mark.parametrize(
    "init", [llm_openai.init_llm_openai, llm_openai.init_llm_openai_async]
)
def test_invalid_budget_beats_missing_openai_key(
    init: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a key the helpers return None; a bad budget must still raise."""
    monkeypatch.setenv(ENV_VAR, "many")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ValueError, match=ENV_VAR):
        init()


def _attempts_made(retrying: Any, error: Exception) -> int:
    """Run a tenacity loop against a call that always fails, without sleeping.

    Args:
        retrying: The tenacity controller an SDK built from our settings.
        error: The transient error every attempt raises.

    Returns:
        How many times the call was attempted before the loop gave up.
    """
    calls = 0
    retrying.wait = lambda *args, **kwargs: 0
    try:
        for attempt in retrying:
            with attempt:
                calls += 1
                raise error
    except type(error):
        pass
    return calls


@pytest.mark.parametrize("attempts", [1, 4])
def test_voyage_sdk_makes_exactly_the_budgeted_attempts(
    attempts: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Voyage's own retry loop stops after exactly the budgeted attempts.

    Pins private voyageai 0.3.7 internals (`Client._make_retry_controller`);
    may need updating on upgrade.
    """
    from voyageai import error as voyage_error

    monkeypatch.setenv(ENV_VAR, str(attempts))
    monkeypatch.setenv("VOYAGE_API_KEY", "test-key")

    controller = embed.get_voyage_client()._make_retry_controller()

    assert (
        _attempts_made(controller, voyage_error.RateLimitError("slow down")) == attempts
    )


def _gemini_retry_controller(monkeypatch: pytest.MonkeyPatch, attempts: int) -> Any:
    """Build the tenacity loop google-genai derives from our retry options.

    Pins private google-genai 1.59.0 internals (`_api_client.retry_args`);
    may need updating on upgrade.
    """
    import tenacity
    from google.genai import _api_client

    monkeypatch.setenv(ENV_VAR, str(attempts))
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(gemini_transcript.genai, "Client", _Recorder)
    retry_options = (
        gemini_transcript.get_gemini_client().kwargs["http_options"].retry_options
    )
    return tenacity.Retrying(**_api_client.retry_args(retry_options))


@pytest.mark.parametrize("attempts", [1, 4])
def test_gemini_sdk_makes_exactly_the_budgeted_attempts(
    attempts: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    from google.genai import errors

    controller = _gemini_retry_controller(monkeypatch, attempts)
    overloaded = errors.APIError(503, {"error": {"message": "overloaded"}})

    assert _attempts_made(controller, overloaded) == attempts


def test_gemini_sdk_does_not_retry_a_server_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 504 means the request outlived X-Server-Timeout; resending repeats it."""
    from google.genai import errors

    controller = _gemini_retry_controller(monkeypatch, 4)
    deadline = errors.APIError(504, {"error": {"message": "deadline exceeded"}})

    assert _attempts_made(controller, deadline) == 1


@pytest.mark.parametrize(("attempts", "retries"), [(1, 0), (4, 3), (10, 9)])
def test_openai_sdk_keeps_the_retry_count(
    attempts: int, retries: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The SDK counts retries after the first call: attempts minus one."""
    monkeypatch.setenv(ENV_VAR, str(attempts))
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    client = llm_openai.init_llm_openai()

    assert client is not None
    assert client.max_retries == retries
    assert client.timeout.read == llm_openai.OPENAI_REQUEST_TIMEOUT_SECONDS
    assert client.timeout.connect == llm_openai.OPENAI_CONNECT_TIMEOUT_SECONDS
