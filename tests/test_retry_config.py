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
    assert retry_config.DEFAULT_PROVIDER_MAX_ATTEMPTS == 5


def test_env_is_read_at_call_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, "2")
    assert retry_config.get_provider_max_attempts() == 2

    monkeypatch.setenv(ENV_VAR, "7")
    assert retry_config.get_provider_max_attempts() == 7


def test_blank_env_falls_back_to_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, "   ")
    assert retry_config.get_provider_max_attempts() == (
        retry_config.DEFAULT_PROVIDER_MAX_ATTEMPTS
    )


def test_env_overrides_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, " 3 ")
    assert retry_config.get_provider_max_attempts() == 3


def test_one_attempt_disables_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, "1")
    assert retry_config.get_provider_max_attempts() == 1


def test_upper_bound_is_ten() -> None:
    assert retry_config.MAX_PROVIDER_MAX_ATTEMPTS == 10


def test_upper_bound_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, "10")
    assert retry_config.get_provider_max_attempts() == 10


def test_value_above_upper_bound_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, "11")
    with pytest.raises(ValueError, match=rf"{ENV_VAR}.*1 and 10.*'11'"):
        retry_config.get_provider_max_attempts()


@pytest.mark.parametrize("value", ["0", "-2", "many", "2.5", "11", "1000"])
def test_invalid_value_is_rejected(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, value)
    with pytest.raises(ValueError, match=ENV_VAR):
        retry_config.get_provider_max_attempts()


def test_gemini_client_retries_transient_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(ENV_VAR, "4")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(gemini_transcript.genai, "Client", _Recorder)

    client = gemini_transcript.get_gemini_client()

    retry_options = client.kwargs["http_options"].retry_options
    assert client.kwargs["api_key"] == "test-key"
    assert retry_options.attempts == 4
    assert retry_options.initial_delay == gemini_transcript.GEMINI_RETRY_INITIAL_DELAY


def test_voyage_client_retries_transient_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(ENV_VAR, "4")
    monkeypatch.setattr(embed.voyageai, "Client", _Recorder)

    client = embed.get_voyage_client()

    # voyageai counts attempts, first call included, despite the name.
    assert client.kwargs["max_retries"] == 4


@pytest.mark.parametrize(
    ("init", "client_class"),
    [
        (llm_openai.init_llm_openai, "OpenAI"),
        (llm_openai.init_llm_openai_async, "AsyncOpenAI"),
    ],
)
def test_openai_clients_retry_transient_errors(
    init: Any, client_class: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV_VAR, "4")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(llm_openai, client_class, _Recorder)

    client = init()

    # openai counts retries after the first call.
    assert client.kwargs["max_retries"] == 3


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


def test_voyage_sdk_makes_exactly_the_budgeted_attempts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Voyage's own retry loop stops after exactly the budgeted attempts.

    Pins private voyageai 0.3.7 internals (`Client._make_retry_controller`);
    may need updating on upgrade.
    """
    from voyageai import error as voyage_error

    monkeypatch.setenv(ENV_VAR, "4")
    monkeypatch.setenv("VOYAGE_API_KEY", "test-key")

    controller = embed.get_voyage_client()._make_retry_controller()

    assert _attempts_made(controller, voyage_error.RateLimitError("slow down")) == 4


def test_gemini_sdk_makes_exactly_the_budgeted_attempts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gemini's own retry loop stops after exactly the budgeted attempts.

    Pins private google-genai 1.59.0 internals (`_api_client.retry_args`);
    may need updating on upgrade.
    """
    import tenacity
    from google.genai import _api_client, errors

    monkeypatch.setenv(ENV_VAR, "4")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(gemini_transcript.genai, "Client", _Recorder)
    retry_options = (
        gemini_transcript.get_gemini_client().kwargs["http_options"].retry_options
    )

    controller = tenacity.Retrying(**_api_client.retry_args(retry_options))
    overloaded = errors.APIError(503, {"error": {"message": "overloaded"}})

    assert _attempts_made(controller, overloaded) == 4


def test_openai_sdk_keeps_the_retry_count(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_VAR, "4")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    client = llm_openai.init_llm_openai()

    # 3 retries after the first call: 4 attempts in all.
    assert client is not None
    assert client.max_retries == 3
