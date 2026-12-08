"""What the pipeline stages write to the database on success and on failure."""

from contextlib import contextmanager
from datetime import datetime, timezone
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

    # The model first, without a stage; the stage once the transcript is stored.
    model, stage = writes["updates"]
    assert (len(done), failed, writes["errors"]) == (1, [], [])
    assert "processing_stage" not in model
    assert model["transcription_model"] == "model-x"
    assert model["transcribed_at"].tzinfo == timezone.utc
    assert stage["processing_stage"] == ProcessingStage.FORMATTED_TRANSCRIPT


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


# --- a transcript is only a success once the database says so -----------


def transcribed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make Gemini return a transcript at once."""
    monkeypatch.setattr(
        stages,
        "transcribe_with_gemini",
        lambda path, description: {
            "formatted_text": "Bonjour",
            "_metadata": {"model": "model-x"},
        },
    )


def test_failed_stage_write_keeps_the_episode_out_of_the_next_stage(
    writes: dict[str, list], monkeypatch: pytest.MonkeyPatch
) -> None:
    transcribed(monkeypatch)

    def update(*args: Any, **fields: Any) -> None:
        if "processing_stage" in fields:
            raise RuntimeError("database down")
        writes["updates"].append(fields)

    monkeypatch.setattr(stages, "update_episode_in_db", update)

    done, failed = stages.run_transcription_stage([with_audio()])

    assert (done, len(failed)) == ([], 1)
    assert writes["errors"] == [
        (UUID, ProcessingStage.FORMATTED_TRANSCRIPT, "database down")
    ]


class BrokenBucket:
    """A bucket whose every call fails."""

    def file_exist(self, workspace: str, filename: str) -> bool:
        raise RuntimeError("bucket down")


def test_failed_cloud_save_keeps_the_episode_out_and_keeps_the_model(
    writes: dict[str, list], monkeypatch: pytest.MonkeyPatch
) -> None:
    transcribed(monkeypatch)
    monkeypatch.setattr(stages, "get_cloud_storage", BrokenBucket)

    done, failed = stages.run_transcription_stage([with_audio()], cloud_storage=True)

    assert (done, len(failed)) == ([], 1)
    assert writes["errors"] == [
        (UUID, ProcessingStage.FORMATTED_TRANSCRIPT, "bucket down")
    ]
    # The local transcript exists now and a later run reuses it without a
    # model: the model and time must already be stored, without a stage.
    (update,) = writes["updates"]
    assert update["transcription_model"] == "model-x"
    assert "processing_stage" not in update


# --- a failure that cannot be recorded does not stop the stage -----------


@pytest.fixture
def unrecordable(writes: dict[str, list], monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every failure record raise, as with the database down."""

    def record(uuid: str, stage: ProcessingStage, message: str) -> None:
        raise RuntimeError("database down")

    monkeypatch.setattr(stages, "record_episode_error", record)


def test_unrecorded_transcription_failure_does_not_stop_the_stage(
    unrecordable: None, caplog: pytest.LogCaptureFixture
) -> None:
    missing = [
        episode(audio_file_path="data/Show A/audio/missing.mp3"),
        episode(episode_id=2, audio_file_path="data/Show A/audio/missing2.mp3"),
    ]

    done, failed = stages.run_transcription_stage(missing)

    assert (done, len(failed)) == ([], 2)
    assert "Audio file not found" in caplog.text
    assert "database down" in caplog.text


def test_unrecorded_download_failure_does_not_stop_the_stage(
    unrecordable: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(stages, "get_existing_files", lambda workspace: set())
    monkeypatch.setattr(stages, "download_episode", lambda *args: (False, None))

    done, failed = stages.run_download_stage([episode(), episode(episode_id=2)])

    assert (done, len(failed)) == ([], 2)


def test_unrecorded_embedding_failure_does_not_stop_the_stage(
    unrecordable: None, index: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        stages,
        "process_episode_embedding",
        lambda **kwargs: {"success": False, "error": "index down"},
    )
    path = "transcript.txt"

    done, failed = stages.run_embedding_stage(
        [
            episode(formatted_transcript_path=path),
            episode(episode_id=2, formatted_transcript_path=path),
        ]
    )

    assert (done, len(failed)) == ([], 2)


# --- stage writers outside the pipeline clear a recorded failure too ----


@pytest.fixture
def failed_episode(memory_db):
    """One episode, transcribed, whose embedding failed; returns the factory."""
    from src.db.models import Episode, Podcast

    with memory_db() as session:
        session.add_all(
            [
                Podcast(id=1, name="Show A", slug="show-a", feed_url="https://a/rss"),
                Episode(
                    uuid=UUID,
                    podcast_id=1,
                    episode_id=1,
                    title="One",
                    guid="guid-1",
                    published_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
                    audio_url="https://a/1.mp3",
                    processing_stage=ProcessingStage.SYNCED,
                    error_stage=ProcessingStage.EMBEDDED,
                    error_message="index down",
                    error_at=datetime(2024, 6, 1, tzinfo=timezone.utc),
                ),
            ]
        )
        session.commit()
    return memory_db


def stored(factory) -> tuple:
    """Stage and the three failure columns of the seeded episode."""
    from src.db.models import Episode

    with factory() as session:
        row = session.query(Episode).filter_by(uuid=UUID).one()
        return (row.processing_stage, row.error_stage, row.error_message, row.error_at)


def test_embedder_stage_write_clears_the_failure(failed_episode) -> None:
    from src.embedder.embed import update_episode_processing_stage

    assert update_episode_processing_stage(UUID) is True
    assert stored(failed_episode) == (ProcessingStage.EMBEDDED, None, None, None)


def test_audio_scraper_stage_write_clears_the_failure(failed_episode) -> None:
    from src.ingestion.audio_scrap import update_episode_status

    assert update_episode_status(UUID, "data/Show A/audio/1.mp3") is True
    assert stored(failed_episode) == (
        ProcessingStage.AUDIO_DOWNLOADED,
        None,
        None,
        None,
    )


def test_transcription_cli_stage_write_clears_the_failure(failed_episode) -> None:
    from src.transcription.__main__ import update_episode_transcript_path

    assert update_episode_transcript_path(UUID, "t.txt") is True
    assert stored(failed_episode) == (
        ProcessingStage.FORMATTED_TRANSCRIPT,
        None,
        None,
        None,
    )


def test_reset_episode_clears_the_failure_so_the_pipeline_selects_it() -> None:
    from types import SimpleNamespace

    from scripts.reset_episodes import reset_episode

    target = SimpleNamespace(
        uuid=UUID,
        episode_id=1,
        title="One",
        processing_stage=ProcessingStage.EMBEDDED,
        error_stage=ProcessingStage.EMBEDDED,
        error_message="index down",
        error_at=datetime(2024, 6, 1, tzinfo=timezone.utc),
    )
    deleted: list[str] = []
    client = SimpleNamespace(delete=lambda **kwargs: deleted.append("points"))

    reset_episode(None, client, "test", target)

    assert deleted == ["points"]
    assert (
        target.processing_stage,
        target.error_stage,
        target.error_message,
        target.error_at,
    ) == (ProcessingStage.AUDIO_DOWNLOADED, None, None, None)
