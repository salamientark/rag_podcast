"""Tests for the summarization stage: where the transcript is read from.

The bucket, the model call and the database are stubbed.
"""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from src.pipeline import stages

OLD_PROVIDER_URL = (
    "https://podcasts.ams3.digitaloceanspaces.com/"
    "Show A/transcripts/episode_007/formatted_episode_007.txt"
)


class FakeStorage:
    """A bucket with no summary yet and no readable transcript."""

    bucket_name = "podcasts"

    def get_client(self) -> None:
        return None

    def object_exists(self, key: str) -> bool:
        return False

    def key_from_url(self, url: str) -> str:
        raise AssertionError(f"transcript must be read through the resolver: {url}")


@pytest.fixture
def summarized(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Stub the stores; return the transcripts handed to the model."""
    seen: list[str] = []

    async def summarize(text: str) -> str:
        seen.append(text)
        return "summary"

    monkeypatch.setattr(stages, "get_cloud_storage", FakeStorage)
    monkeypatch.setattr(stages, "make_file_url", lambda bucket, key: f"url:{key}")
    monkeypatch.setattr(
        stages, "save_summary_to_cloud", lambda bucket, key, text: f"url:{key}"
    )
    monkeypatch.setattr(stages, "update_episode_in_db", lambda *a, **k: None)
    monkeypatch.setattr(stages, "summarize", summarize)
    return seen


def make_episode(transcript_path: str | None) -> dict[str, Any]:
    return {
        "uuid": "u-7",
        "title": "Episode 7",
        "podcast": "Show A",
        "episode_id": 7,
        "formatted_transcript_path": transcript_path,
    }


def test_summary_reads_the_transcript_the_resolver_returns(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, summarized: list[str]
) -> None:
    local_copy = tmp_path / "formatted_episode_007.txt"
    local_copy.write_text("bonjour", encoding="utf-8")
    monkeypatch.setattr(stages, "resolve_local_transcript", lambda episode: local_copy)

    updated, failed = asyncio.run(
        stages.run_summarization_stage([make_episode(OLD_PROVIDER_URL)])
    )

    assert failed == []
    assert summarized == ["bonjour"]
    assert updated[0]["summary_path"] == "url:Show A/summaries/episode_007_summary.txt"


def test_summary_failure_to_resolve_is_reported_per_episode(
    monkeypatch: pytest.MonkeyPatch, summarized: list[str]
) -> None:
    def unresolved(episode: dict[str, Any]) -> Path:
        raise ValueError("URL does not belong to bucket")

    monkeypatch.setattr(stages, "resolve_local_transcript", unresolved)

    updated, failed = asyncio.run(
        stages.run_summarization_stage([make_episode(OLD_PROVIDER_URL)])
    )

    assert updated == []
    assert summarized == []
    assert failed[0]["finish_reason"] == "summarization_failed"
    assert failed[0]["episode_id"] == 7


def test_summary_skips_an_empty_transcript(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, summarized: list[str]
) -> None:
    empty = tmp_path / "empty.txt"
    empty.write_text("  \n", encoding="utf-8")
    monkeypatch.setattr(stages, "resolve_local_transcript", lambda episode: empty)

    updated, failed = asyncio.run(
        stages.run_summarization_stage([make_episode(OLD_PROVIDER_URL)])
    )

    assert (updated, failed, summarized) == ([], [], [])
