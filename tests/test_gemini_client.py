"""Tests for the Gemini client factory and its use by the transcription call."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from src import retry_config
from src.transcription import gemini_transcript

TRANSCRIPT_TEXT = "**Speakers:**\n* **Host:** Host\n\n[00:00] **Host:** Hello."


class _Recorder:
    """Stand-in for `genai.Client`: records how it was constructed."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.args = args
        self.kwargs = kwargs


class _FakeFiles:
    def __init__(self) -> None:
        self.uploaded: list[str] = []

    def upload(self, *, file: str) -> str:
        self.uploaded.append(file)
        return "uploaded-audio-handle"


class _FakeModels:
    def __init__(self, response: Any) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []

    def generate_content(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return self.response


class _FakeClient:
    """Minimal `genai.Client` double for `transcribe_with_gemini`."""

    def __init__(self, response: Any) -> None:
        self.files = _FakeFiles()
        self.models = _FakeModels(response)
        self.closed = False

    def close(self) -> None:
        self.closed = True


@pytest.fixture(autouse=True)
def _no_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep a developer's local .env from leaking into the tests."""
    monkeypatch.setattr(retry_config, "load_dotenv", lambda: False)
    monkeypatch.setattr(gemini_transcript, "load_dotenv", lambda: False)


@pytest.fixture
def audio_file(tmp_path: Path) -> Path:
    path = tmp_path / "episode_001.mp3"
    path.write_bytes(b"not really audio")
    return path


def _install_fake_client(monkeypatch: pytest.MonkeyPatch, response: Any) -> _FakeClient:
    fake = _FakeClient(response)
    monkeypatch.setattr(gemini_transcript, "get_gemini_client", lambda: fake)
    return fake


def test_missing_api_key_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        gemini_transcript.get_gemini_client()


@pytest.mark.parametrize("attempts", [1, 4, 10])
def test_client_built_with_timeout_and_retry_budget(
    attempts: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("PROVIDER_MAX_ATTEMPTS", str(attempts))
    monkeypatch.setattr(gemini_transcript.genai, "Client", _Recorder)

    client = gemini_transcript.get_gemini_client()

    http_options = client.kwargs["http_options"]
    assert client.kwargs["api_key"] == "test-key"
    assert http_options.timeout == gemini_transcript.GEMINI_REQUEST_TIMEOUT_MS
    assert http_options.retry_options.attempts == attempts
    # 504 is the server deadline (X-Server-Timeout): never resent.
    assert http_options.retry_options.http_status_codes == [408, 429, 500, 502, 503]
    assert (
        http_options.retry_options.initial_delay
        == gemini_transcript.GEMINI_RETRY_INITIAL_DELAY
    )


def test_transcribe_uses_get_gemini_client(
    monkeypatch: pytest.MonkeyPatch, audio_file: Path
) -> None:
    response = SimpleNamespace(text=TRANSCRIPT_TEXT, candidates=[], usage_metadata=None)
    fake = _install_fake_client(monkeypatch, response)

    result = gemini_transcript.transcribe_with_gemini(
        audio_file, "An episode", model="test-model"
    )

    assert fake.files.uploaded == [str(audio_file)]
    assert len(fake.models.calls) == 1
    call = fake.models.calls[0]
    assert call["model"] == "test-model"
    assert call["contents"][1] == "uploaded-audio-handle"
    assert fake.closed
    assert result["transcript"]["text"] == TRANSCRIPT_TEXT
    assert result["formatted_text"] == TRANSCRIPT_TEXT
    assert result["_metadata"]["model"] == "test-model"


@pytest.mark.parametrize("text", [None, "", "   \n"])
def test_empty_response_raises_with_finish_reason(
    text: str | None, monkeypatch: pytest.MonkeyPatch, audio_file: Path
) -> None:
    candidate = SimpleNamespace(finish_reason="SAFETY", safety_ratings=None)
    response = SimpleNamespace(text=text, candidates=[candidate], usage_metadata=None)
    fake = _install_fake_client(monkeypatch, response)

    with pytest.raises(Exception, match="Gemini returned no text") as exc_info:
        gemini_transcript.transcribe_with_gemini(
            audio_file, "An episode", model="test-model"
        )

    assert "finish_reason=SAFETY" in str(exc_info.value)
    assert len(fake.models.calls) == 1
    assert fake.closed


def test_missing_audio_file_raises_before_client(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def _no_client() -> None:
        raise AssertionError("client must not be built for a missing file")

    monkeypatch.setattr(gemini_transcript, "get_gemini_client", _no_client)
    with pytest.raises(FileNotFoundError):
        gemini_transcript.transcribe_with_gemini(
            tmp_path / "missing.mp3", "An episode", model="test-model"
        )
