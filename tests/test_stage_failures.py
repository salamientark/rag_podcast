"""What the pipeline stages write to the database on success and on failure."""

from contextlib import contextmanager
from datetime import timezone
from pathlib import Path
from typing import Any

import pytest

from src.db import ProcessingStage
from src.pipeline import stages

UUID = "0190a000-0000-7000-8000-000000000001"


@pytest.fixture
def writes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, list]:
    """Record database writes of the stages; run them in an empty directory."""
    recorded: dict[str, list] = {"updates": [], "errors": []}
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        stages,
        "update_episode_in_db",
        lambda *args, **fields: recorded["updates"].append(fields),
    )
    monkeypatch.setattr(
        stages,
        "record_episode_error",
        lambda uuid, stage, message: recorded["errors"].append((uuid, stage, message)),
    )
    return recorded


def episode(**fields: Any) -> dict[str, Any]:
    return {
        "uuid": UUID,
        "podcast": "Show A",
        "episode_id": 1,
        "title": "One",
        "description": "",
        "audio_url": "https://cdn.example/1.mp3",
        **fields,
    }


def with_audio() -> dict[str, Any]:
    audio = Path("data/Show A/audio/episode_001_one.mp3")
    audio.parent.mkdir(parents=True)
    audio.write_bytes(b"mp3")
    return episode(audio_file_path=str(audio))


# --- transcription -------------------------------------------------------


def test_fresh_transcript_records_its_model_and_time(
    writes: dict[str, list], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        stages,
        "transcribe_with_gemini",
        lambda path, description: {
            "formatted_text": "Bonjour",
            "_metadata": {"model": "model-x"},
        },
    )

    done, failed = stages.run_transcription_stage([with_audio()])

    (update,) = writes["updates"]
    assert (len(done), failed, writes["errors"]) == (1, [], [])
    assert update["processing_stage"] == ProcessingStage.FORMATTED_TRANSCRIPT
    assert update["transcription_model"] == "model-x"
    assert update["transcribed_at"].tzinfo == timezone.utc


def test_reused_transcript_keeps_the_recorded_model(
    writes: dict[str, list], monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(path: Path, description: str) -> dict:
        raise AssertionError("an existing transcript must not be transcribed again")

    monkeypatch.setattr(stages, "transcribe_with_gemini", never)
    target = with_audio()
    transcript = Path("data/Show A/transcripts/episode_001/formatted_episode_001.txt")
    transcript.parent.mkdir(parents=True)
    transcript.write_text("Bonjour", encoding="utf-8")

    stages.run_transcription_stage([target])

    (update,) = writes["updates"]
    assert "transcription_model" not in update
    assert "transcribed_at" not in update


def test_failed_transcription_is_recorded_and_the_stage_is_kept(
    writes: dict[str, list],
) -> None:
    done, failed = stages.run_transcription_stage(
        [episode(audio_file_path="data/Show A/audio/missing.mp3")]
    )

    ((uuid, stage, message),) = writes["errors"]
    assert (done, len(failed), writes["updates"]) == ([], 1, [])
    assert (uuid, stage) == (UUID, ProcessingStage.FORMATTED_TRANSCRIPT)
    assert "Audio file not found" in message


# --- download ------------------------------------------------------------


def test_failed_download_is_recorded(
    writes: dict[str, list], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(stages, "get_existing_files", lambda workspace: set())
    monkeypatch.setattr(stages, "download_episode", lambda *args: (False, None))

    done, failed = stages.run_download_stage([episode()])

    assert (done, len(failed), writes["updates"]) == ([], 1, [])
    assert writes["errors"] == [
        (UUID, ProcessingStage.AUDIO_DOWNLOADED, "Download returned failure")
    ]


# --- embedding -----------------------------------------------------------


@pytest.fixture
def index(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stand in for the search index and the transcript file."""

    @contextmanager
    def client():
        yield object()

    monkeypatch.setenv("QDRANT_COLLECTION_NAME", "test")
    monkeypatch.setattr(stages, "load_dotenv", lambda: False)
    monkeypatch.setattr(stages, "get_qdrant_client", client)
    monkeypatch.setattr(stages, "create_collection", lambda client, name: None)
    monkeypatch.setattr(
        stages, "resolve_local_transcript", lambda episode: Path("transcript.txt")
    )


def test_failed_embedding_is_recorded(
    writes: dict[str, list], index: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        stages,
        "process_episode_embedding",
        lambda **kwargs: {"success": False, "error": "index down"},
    )

    done, failed = stages.run_embedding_stage(
        [episode(formatted_transcript_path="transcript.txt")]
    )

    assert (done, len(failed)) == ([], 1)
    assert writes["errors"] == [(UUID, ProcessingStage.EMBEDDED, "index down")]


def test_episode_without_a_transcript_is_skipped_not_failed(
    writes: dict[str, list], index: None
) -> None:
    done, failed = stages.run_embedding_stage([episode()])

    assert (done, failed, writes["errors"]) == ([], [], [])
