"""Tests for database helpers that need no database."""

from datetime import datetime, timedelta, timezone

import pytest

from src.db.database import validate_database_url
from src.db.models import Episode, Podcast, ProcessingStage
from src.embedder.embed import format_publication_date


@pytest.mark.parametrize(
    ("url", "normalized"),
    [
        (
            "postgresql://user:secret@db.example:6543/podcasts",
            "postgresql://db.example:6543/podcasts",
        ),
        (
            "postgresql+psycopg2://user@db.example/podcasts",
            "postgresql://db.example:5432/podcasts",
        ),
    ],
)
def test_postgres_url_is_accepted_and_normalized(url: str, normalized: str) -> None:
    assert validate_database_url(url) == (True, normalized)


def test_normalized_url_never_carries_the_password() -> None:
    _, normalized = validate_database_url("postgresql://user:secret@host/db")

    assert "secret" not in normalized


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("sqlite:///data/podcast.db", "Only PostgreSQL"),
        ("postgresql:///podcasts", "hostname is missing"),
        ("postgresql://host", "name is missing"),
        ("postgresql://host/", "name is missing"),
    ],
)
def test_other_urls_are_refused_with_a_reason(url: str, reason: str) -> None:
    is_valid, message = validate_database_url(url)

    assert is_valid is False
    assert reason in message


def test_stages_are_declared_in_pipeline_order() -> None:
    # The orchestrator compares stages by their position in the enum.
    assert list(ProcessingStage) == [
        ProcessingStage.SYNCED,
        ProcessingStage.AUDIO_DOWNLOADED,
        ProcessingStage.RAW_TRANSCRIPT,
        ProcessingStage.FORMATTED_TRANSCRIPT,
        ProcessingStage.EMBEDDED,
        ProcessingStage.ERROR,
    ]


def test_episode_number_is_unique_inside_a_podcast_only() -> None:
    unique_sets = {
        tuple(column.name for column in constraint.columns)
        for constraint in Episode.__table__.constraints
        if constraint.__class__.__name__ == "UniqueConstraint"
    }

    assert ("podcast_id", "episode_id") in unique_sets
    assert ("podcast_id", "audio_url") in unique_sets
    assert [column.name for column in Episode.__table__.primary_key] == ["uuid"]


def test_episode_podcast_is_the_podcast_name() -> None:
    episode = Episode(uuid="u1", episode_id=1, title="One")
    episode.podcast_rel = Podcast(name="Show A", slug="show-a", feed_url="https://feed")

    assert episode.podcast == "Show A"


def test_naive_publication_date_is_read_as_utc() -> None:
    assert (
        format_publication_date(datetime(2009, 1, 25, 19, 19, 22))
        == "2009-01-25T19:19:22+00:00"
    )


def test_aware_publication_date_keeps_its_offset() -> None:
    paris = timezone(timedelta(hours=1))

    assert (
        format_publication_date(datetime(2009, 1, 25, 19, 19, 22, tzinfo=paris))
        == "2009-01-25T19:19:22+01:00"
    )
