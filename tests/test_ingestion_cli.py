"""Tests for the `python -m src.ingestion` command line."""

import logging
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

import pytest

from src.ingestion import __main__ as cli

CHANNEL = {"name": "Show A", "description": "About", "language": "fr"}
EPISODE = {
    "guid": "g1",
    "title": "Episode 1",
    "date": datetime(2026, 12, 1, tzinfo=timezone.utc),
    "audio_url": "https://cdn/1.mp3",
}
STATS = {"processed": 1, "added": 1, "updated": 0, "skipped": 0, "errors": 0}


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[Any]]:
    """Replace every collaborator of the CLI and record what it is asked."""
    recorded: dict[str, list[Any]] = {"refresh": [], "sync": []}
    podcast = SimpleNamespace(id=7, name="Show A", feed_url="https://a/rss")

    def fake_sync(episodes: list, podcast_id: int, dry_run: bool) -> dict:
        recorded["sync"].append((podcast_id, dry_run))
        return STATS

    monkeypatch.setattr(cli, "setup_logging", lambda **_: logging.getLogger("t"))
    monkeypatch.setattr(cli, "get_or_create_podcast", lambda _: podcast)
    monkeypatch.setattr(cli, "fetch_feed", lambda feed_url: (CHANNEL, [EPISODE]))
    monkeypatch.setattr(
        cli,
        "update_podcast_from_feed",
        lambda podcast_id, channel: recorded["refresh"].append((podcast_id, channel)),
    )
    monkeypatch.setattr(cli, "sync_to_database", fake_sync)
    return recorded


def run(monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    monkeypatch.setattr("sys.argv", ["src.ingestion", "--podcast", "show-a", *args])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    return exit_info.value.code


def test_sync_refreshes_the_podcast_from_the_channel(
    monkeypatch: pytest.MonkeyPatch, calls: dict
) -> None:
    assert run(monkeypatch, "--full-sync") == 0

    assert calls["refresh"] == [(7, CHANNEL)]
    assert calls["sync"] == [(7, False)]


def test_dry_run_leaves_the_podcast_alone(
    monkeypatch: pytest.MonkeyPatch, calls: dict
) -> None:
    assert run(monkeypatch, "--full-sync", "--dry-run") == 0

    assert calls["refresh"] == []
    assert calls["sync"] == [(7, True)]


def test_empty_feed_refreshes_nothing(
    monkeypatch: pytest.MonkeyPatch, calls: dict
) -> None:
    monkeypatch.setattr(cli, "fetch_feed", lambda feed_url: ({}, []))
    monkeypatch.setattr("sys.argv", ["src.ingestion", "--podcast", "show-a"])

    cli.main()

    assert calls["refresh"] == []
    assert calls["sync"] == []
