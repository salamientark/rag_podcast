"""What scripts/reprocess_failed.py does with the failure records it clears."""

import argparse
import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from scripts import reprocess_failed as script
from src.db.models import ProcessingStage

FAILED_AT = datetime(2024, 6, 1, tzinfo=timezone.utc)
NOW = datetime(2024, 7, 1, tzinfo=timezone.utc)


def failed(
    number: int,
    stage: ProcessingStage,
    error_stage: ProcessingStage,
    podcast_id: int = 1,
) -> dict[str, Any]:
    """A failed episode as `get_failed_episodes` returns it."""
    return {
        "uuid": f"u{podcast_id}-{number}",
        "episode_id": number,
        "podcast_id": podcast_id,
        "podcast_name": f"Show {podcast_id}",
        "feed_url": f"https://feed/{podcast_id}",
        "title": f"Episode {number}",
        "processing_stage": stage,
        "error_stage": error_stage,
        "error_message": f"failure of {number}",
    }


class FakeStore:
    """The episodes table as the script sees it: stage and error per uuid."""

    def __init__(self, episodes: list[dict[str, Any]]) -> None:
        self.rows = {
            ep["uuid"]: {"stage": ep["processing_stage"], "error_at": FAILED_AT}
            for ep in episodes
        }
        self.cleared: list[str] = []
        self.recorded: list[tuple[str, ProcessingStage, str]] = []
        self.runs: list[dict[str, Any]] = []

    def clear(self, uuid: str) -> None:
        self.cleared.append(uuid)
        self.rows[uuid]["error_at"] = None

    def record(self, uuid: str, stage: ProcessingStage, message: str) -> None:
        self.recorded.append((uuid, stage, message))
        self.rows[uuid]["error_at"] = NOW

    def states(self, uuids: list[str]) -> dict[str, tuple]:
        return {
            uuid: (self.rows[uuid]["stage"], self.rows[uuid]["error_at"])
            for uuid in uuids
        }


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Install a fake store; `install(episodes, run)` wires one scenario."""
    monkeypatch.chdir(tmp_path)

    def install(episodes: list[dict[str, Any]], run) -> FakeStore:
        fake = FakeStore(episodes)

        async def run_pipeline(**kwargs: Any) -> list[dict[str, Any]]:
            fake.runs.append(kwargs)
            return run(fake, kwargs)

        monkeypatch.setattr(script, "clear_episode_error", fake.clear)
        monkeypatch.setattr(script, "record_episode_error", fake.record)
        monkeypatch.setattr(script, "fetch_episode_states", fake.states)
        monkeypatch.setattr(script, "run_pipeline", run_pipeline)
        return fake

    return install


def embed_all(fake: FakeStore, kwargs: dict[str, Any]) -> list[dict[str, Any]]:
    """A run that brings every selected episode to EMBEDDED."""
    for row in fake.rows.values():
        if row["error_at"] is None:
            row["stage"] = ProcessingStage.EMBEDDED
    return []


# --- (a) an EMBEDDED episode is really reprocessed ------------------------


def test_embedded_failure_is_rerun_with_force_in_its_own_call(store) -> None:
    resumable = failed(
        1, ProcessingStage.AUDIO_DOWNLOADED, ProcessingStage.FORMATTED_TRANSCRIPT
    )
    embedded = failed(2, ProcessingStage.EMBEDDED, ProcessingStage.EMBEDDED)
    fake = store([resumable, embedded], embed_all)

    outcome = asyncio.run(script.reprocess([resumable, embedded]))

    assert [(run["episodes_id"], run["force"]) for run in fake.runs] == [
        ([1], False),
        ([2], True),
    ]
    assert all("sync" not in run["stages"] for run in fake.runs)
    assert outcome.succeeded == ["u1-1", "u1-2"]


# --- (b) a crashed run does not lose the failure records ------------------


def test_crashed_run_restores_the_original_errors(store) -> None:
    stuck = failed(1, ProcessingStage.SYNCED, ProcessingStage.AUDIO_DOWNLOADED)
    advanced = failed(
        2, ProcessingStage.AUDIO_DOWNLOADED, ProcessingStage.FORMATTED_TRANSCRIPT
    )
    embedded = failed(3, ProcessingStage.EMBEDDED, ProcessingStage.EMBEDDED)

    def crash(fake: FakeStore, kwargs: dict[str, Any]) -> list:
        fake.rows["u1-2"]["stage"] = ProcessingStage.FORMATTED_TRANSCRIPT
        raise RuntimeError("bucket down")

    fake = store([stuck, advanced, embedded], crash)

    outcome = asyncio.run(script.reprocess([stuck, advanced, embedded]))

    # The forced call never ran, so the EMBEDDED episode was never cleared.
    assert [run["episodes_id"] for run in fake.runs] == [[1, 2]]
    assert "u1-3" not in fake.cleared
    assert fake.recorded == [("u1-1", ProcessingStage.AUDIO_DOWNLOADED, "failure of 1")]
    assert outcome.crashed_podcasts == [("Show 1", "bucket down")]
    assert outcome.still_failed == ["u1-1", "u1-3"]
    assert outcome.succeeded == []


# --- (c) successes come from the database, not from arithmetic ------------


def test_successes_are_read_back_from_the_database(store) -> None:
    good = failed(1, ProcessingStage.SYNCED, ProcessingStage.AUDIO_DOWNLOADED)
    bad = failed(2, ProcessingStage.SYNCED, ProcessingStage.AUDIO_DOWNLOADED)

    def one_fails_again(fake: FakeStore, kwargs: dict[str, Any]) -> list:
        fake.record("u1-2", ProcessingStage.AUDIO_DOWNLOADED, "again")
        fake.rows["u1-1"]["stage"] = ProcessingStage.EMBEDDED
        # The returned list is not what the count is based on.
        return []

    store([good, bad], one_fails_again)

    outcome = asyncio.run(script.reprocess([good, bad]))

    assert (outcome.succeeded, outcome.still_failed) == (["u1-1"], ["u1-2"])


def test_episode_left_without_error_but_unfinished_is_not_a_success(store) -> None:
    pending = failed(1, ProcessingStage.SYNCED, ProcessingStage.AUDIO_DOWNLOADED)
    store([pending], lambda fake, kwargs: [])

    outcome = asyncio.run(script.reprocess([pending]))

    assert (outcome.succeeded, outcome.still_failed) == ([], [])
    assert outcome.unfinished == ["u1-1"]


def test_each_podcast_gets_its_own_runs(store) -> None:
    first = failed(1, ProcessingStage.SYNCED, ProcessingStage.AUDIO_DOWNLOADED)
    second = failed(1, ProcessingStage.SYNCED, ProcessingStage.AUDIO_DOWNLOADED, 2)
    fake = store([first, second], embed_all)

    asyncio.run(script.reprocess([first, second]))

    assert [run["podcast_id"] for run in fake.runs] == [1, 2]


# --- dry run --------------------------------------------------------------


def test_dry_run_writes_nothing(
    store, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    episode = failed(1, ProcessingStage.SYNCED, ProcessingStage.AUDIO_DOWNLOADED)
    fake = store([episode], embed_all)
    monkeypatch.setattr(
        script,
        "parse_arguments",
        lambda: argparse.Namespace(limit=5, all=False, dry_run=True),
    )
    monkeypatch.setattr(
        script, "setup_logging", lambda **kwargs: logging.getLogger("test")
    )
    monkeypatch.setattr(script, "get_recitation_failures", lambda: set())
    monkeypatch.setattr(
        script, "get_failed_episodes", lambda limit, exclude_episodes: [episode]
    )

    asyncio.run(script.main())

    assert (fake.runs, fake.cleared, fake.recorded) == ([], [], [])
    assert not Path(script.DEFAULT_CSV_FILENAME).exists()
    assert "DRY RUN" in capsys.readouterr().out
