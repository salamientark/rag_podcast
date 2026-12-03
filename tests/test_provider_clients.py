"""Tests for the retry budget and timeout wired into the Voyage and OpenAI clients."""

from types import SimpleNamespace
from typing import Any, Iterator

import pytest

from src import retry_config
from src.embedder import embed
from src.llm import openai as llm_openai

ENV_VAR = "PROVIDER_MAX_ATTEMPTS"


class _Recorder:
    """Stand-in for an SDK client class: records how it was constructed."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.args = args
        self.kwargs = kwargs


class _FakeVoyage(_Recorder):
    """Voyage client whose `embed` returns a canned result."""

    result = SimpleNamespace(embeddings=[[0.1, 0.2]], total_tokens=1)

    def embed(self, *args: Any, **kwargs: Any) -> Any:
        return self.result


@pytest.fixture(autouse=True)
def _isolate(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Block .env loading and reset the cached OpenAI singletons."""
    monkeypatch.setattr(retry_config, "load_dotenv", lambda: False)
    monkeypatch.setattr(embed, "load_dotenv", lambda: False)
    # The OpenAI helpers refuse to build a client unless a .env file was found.
    monkeypatch.setattr(llm_openai, "load_dotenv", lambda: True)
    monkeypatch.setenv(ENV_VAR, "4")
    llm_openai._sync_client = None
    llm_openai._async_client = None
    yield
    llm_openai._sync_client = None
    llm_openai._async_client = None


def _assert_openai_timeout(timeout: Any) -> None:
    """Check the long read timeout did not also become the connect timeout."""
    assert timeout.read == llm_openai.OPENAI_REQUEST_TIMEOUT_SECONDS
    assert timeout.connect == llm_openai.OPENAI_CONNECT_TIMEOUT_SECONDS


@pytest.mark.parametrize("attempts", [1, 4, 10])
def test_get_voyage_client_passes_budget_and_timeout(
    attempts: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV_VAR, str(attempts))
    monkeypatch.setattr(embed.voyageai, "Client", _FakeVoyage)
    client = embed.get_voyage_client()
    # voyageai counts attempts, first call included, despite the name.
    assert client.kwargs == {
        "max_retries": attempts,
        "timeout": embed.VOYAGE_REQUEST_TIMEOUT_SECONDS,
    }


def test_embed_text_uses_configured_client(monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[_FakeVoyage] = []

    def factory(**kwargs: Any) -> _FakeVoyage:
        fake = _FakeVoyage(**kwargs)
        built.append(fake)
        return fake

    monkeypatch.setattr(embed.voyageai, "Client", factory)
    monkeypatch.setattr(
        embed,
        "check_voyage_limits",
        lambda texts, model: {
            "fits": True,
            "issues": [],
            "total_tokens": 1,
            "model_limits": {"context_length": 1000},
        },
    )
    result = embed.embed_text("x")
    assert result.embeddings == [[0.1, 0.2]]
    assert len(built) == 1
    assert built[0].kwargs["max_retries"] == 4
    assert built[0].kwargs["timeout"] == embed.VOYAGE_REQUEST_TIMEOUT_SECONDS


@pytest.mark.parametrize(
    ("init", "attr"),
    [
        (llm_openai.init_llm_openai, "OpenAI"),
        (llm_openai.init_llm_openai_async, "AsyncOpenAI"),
    ],
)
def test_init_returns_none_without_key(
    init: Any, attr: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(llm_openai, attr, _Recorder)
    assert init() is None


@pytest.mark.parametrize(
    ("init", "attr"),
    [
        (llm_openai.init_llm_openai, "OpenAI"),
        (llm_openai.init_llm_openai_async, "AsyncOpenAI"),
    ],
)
@pytest.mark.parametrize(("attempts", "retries"), [(1, 0), (4, 3), (10, 9)])
def test_init_passes_timeout_and_retries(
    init: Any,
    attr: str,
    attempts: int,
    retries: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(ENV_VAR, str(attempts))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(llm_openai, attr, _Recorder)
    client = init()
    # openai counts retries after the first call.
    assert client.kwargs["max_retries"] == retries
    assert client.kwargs["api_key"] == "sk-test"
    _assert_openai_timeout(client.kwargs["timeout"])


@pytest.mark.parametrize(
    ("init", "attr"),
    [
        (llm_openai.init_llm_openai, "OpenAI"),
        (llm_openai.init_llm_openai_async, "AsyncOpenAI"),
    ],
)
def test_init_returns_none_when_the_sdk_rejects_the_arguments(
    init: Any, attr: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _reject(**kwargs: Any) -> None:
        raise ValueError("bad client argument")

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(llm_openai, attr, _reject)
    assert init() is None


@pytest.mark.parametrize(
    ("getter", "attr"),
    [
        (llm_openai.get_openai_sync_client, "OpenAI"),
        (llm_openai.get_openai_async_client, "AsyncOpenAI"),
    ],
)
def test_cached_getters_build_once_with_budget(
    getter: Any, attr: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(llm_openai, attr, _Recorder)
    first = getter()
    assert first.kwargs["max_retries"] == 3
    _assert_openai_timeout(first.kwargs["timeout"])
    assert getter() is first
