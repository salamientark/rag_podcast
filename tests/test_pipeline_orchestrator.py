"""Tests for stage selection and stage ordering in the pipeline orchestrator."""

import asyncio
from typing import Any

import pytest

from src import retry_config
from src.db import ProcessingStage
from src.pipeline import orchestrator
from src.pipeline.orchestrator import get_last_requested_stage, run_pipeline

EPISODE = {"uuid": "u1", "episode_id": 1, "podcast": "Show A", "title": "One"}


@pytest.mark.parametrize(
    ("stages", "expected"),
    [
        (["sync"], ProcessingStage.SYNCED),
        (["sync", "download"], ProcessingStage.AUDIO_DOWNLOADED),
        (["embed", "sync"], ProcessingStage.EMBEDDED),
        (["download", "format_transcript"], ProcessingStage.FORMATTED_TRANSCRIPT),
        (["unknown", "download"], ProcessingStage.AUDIO_DOWNLOADED),
    ],
)
def test_last_requested_stage_is_the_furthest_one(
    stages: list[str], expected: ProcessingStage
) -> None:
    assert get_last_requested_stage(stages) == expected


def test_last_requested_stage_of_unknown_names_is_none() -> None:
    assert get_last_requested_stage(["unknown"]) is None


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace every stage with a recorder; no database, no network."""
    recorded: list[str] = []
    # Keep a developer's local .env out of the retry budget check.
    monkeypatch.setattr(retry_config, "load_dotenv", lambda: False)
    monkeypatch.delenv("PROVIDER_MAX_ATTEMPTS", raising=False)

    def stage(name: str, failed: list[dict[str, Any]] | None = None):
        def run(episodes: list[dict[str, Any]], *args: Any, **kwargs: Any):
            recorded.append(name)
            return episodes, failed or []

        return run

    async def summarize(episodes: list[dict[str, Any]], force: bool):
        recorded.append("summarize")
        return episodes, []

    monkeypatch.setattr(
        orchestrator,
        "run_sync_stage",
        lambda podcast_id, feed_url: recorded.append("sync"),
    )
    monkeypatch.setattr(orchestrator, "run_download_stage", stage("download"))
    monkeypatch.setattr(orchestrator, "run_transcription_stage", stage("transcribe"))
    monkeypatch.setattr(orchestrator, "run_summarization_stage", summarize)
    monkeypatch.setattr(orchestrator, "run_embedding_stage", stage("embed"))
    monkeypatch.setattr(orchestrator, "filter_episode", lambda *args: [dict(EPISODE)])
    return recorded


def test_all_stages_run_in_order_by_default(calls: list[str]) -> None:
    failures = asyncio.run(run_pipeline(podcast_id=1, feed_url="https://feed"))

    assert calls == ["sync", "download", "transcribe", "summarize", "embed"]
    assert failures == []


def test_sync_is_skipped_without_a_feed_url(calls: list[str]) -> None:
    asyncio.run(run_pipeline(podcast_id=1))

    assert "sync" not in calls


def test_only_requested_stages_run(calls: list[str]) -> None:
    asyncio.run(run_pipeline(podcast_id=1, stages=["embed"]))

    assert calls == ["embed"]


def test_summary_runs_with_the_transcription_stage(calls: list[str]) -> None:
    asyncio.run(run_pipeline(podcast_id=1, stages=["format_transcript"]))

    assert calls == ["transcribe", "summarize"]


def test_force_runs_every_stage_whatever_was_requested(calls: list[str]) -> None:
    asyncio.run(run_pipeline(podcast_id=1, stages=["embed"], force=True))

    assert calls == ["download", "transcribe", "summarize", "embed"]


def test_nothing_runs_when_no_episode_matches(
    calls: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(orchestrator, "filter_episode", lambda *args: [])

    assert asyncio.run(run_pipeline(podcast_id=1)) == []
    assert calls == []


def test_failures_of_a_stage_are_returned(
    calls: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    failed = {"episode_id": 1, "finish_reason": "embedding_failed"}
    monkeypatch.setattr(
        orchestrator, "run_embedding_stage", lambda episodes: ([], [failed])
    )

    assert asyncio.run(run_pipeline(podcast_id=1)) == [failed]


def test_missing_podcast_id_is_refused(calls: list[str]) -> None:
    with pytest.raises(ValueError, match="podcast_id must be provided"):
        asyncio.run(run_pipeline())


@pytest.mark.parametrize("value", ["many", "0", "-1", "11"])
def test_bad_retry_budget_aborts_before_any_stage_or_episode_update(
    value: str, calls: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A bad PROVIDER_MAX_ATTEMPTS must stop the run, not mark episodes ERROR."""
    selected: list[Any] = []
    monkeypatch.setattr(
        orchestrator, "filter_episode", lambda *args: selected.append(args) or []
    )
    monkeypatch.setenv("PROVIDER_MAX_ATTEMPTS", value)

    with pytest.raises(ValueError, match="PROVIDER_MAX_ATTEMPTS"):
        asyncio.run(run_pipeline(podcast_id=1, feed_url="https://feed"))

    assert calls == []
    assert selected == []


def test_valid_retry_budget_lets_the_run_proceed(
    calls: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROVIDER_MAX_ATTEMPTS", "10")

    asyncio.run(run_pipeline(podcast_id=1, stages=["embed"]))

    assert calls == ["embed"]


def test_cli_retry_check_accepts_default_and_valid_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.pipeline.__main__ import check_retry_budget

    monkeypatch.setattr(retry_config, "load_dotenv", lambda: False)
    monkeypatch.delenv("PROVIDER_MAX_ATTEMPTS", raising=False)
    assert check_retry_budget() is None
    monkeypatch.setenv("PROVIDER_MAX_ATTEMPTS", "3")
    assert check_retry_budget() is None


@pytest.mark.parametrize("value", ["many", "0", "-1", "11"])
def test_cli_retry_check_reports_a_bad_value(
    value: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The CLI runs this before --dry-run exits, so a dry run catches it too."""
    from src.pipeline.__main__ import check_retry_budget

    monkeypatch.setattr(retry_config, "load_dotenv", lambda: False)
    monkeypatch.setenv("PROVIDER_MAX_ATTEMPTS", value)
    message = check_retry_budget()
    assert message is not None
    assert "PROVIDER_MAX_ATTEMPTS" in message
