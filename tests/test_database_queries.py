"""Tests for the database queries, on an in-memory database."""

from datetime import datetime
from typing import Any

import pytest
from sqlalchemy.exc import IntegrityError

from src.db import database
from src.db.models import Episode, Podcast, ProcessingStage
from src.mcp.podcast_lookup import load_podcasts, resolve_podcast
from src.pipeline.orchestrator import filter_episode

STAGES = {
    1: ProcessingStage.EMBEDDED,
    2: ProcessingStage.ERROR,
    3: ProcessingStage.SYNCED,
    4: ProcessingStage.FORMATTED_TRANSCRIPT,
}


def _episode(podcast_id: int, number: int, **fields: Any) -> Episode:
    values = {
        "uuid": f"p{podcast_id}-e{number}",
        "podcast_id": podcast_id,
        "episode_id": number,
        "title": f"Titre {number}",
        "published_date": datetime(2024, number, 10, 7, 0),
        "audio_url": f"https://audio/{podcast_id}/{number}.mp3",
        "processing_stage": STAGES[number],
        **fields,
    }
    return Episode(**values)


@pytest.fixture
def db(memory_db):
    """Two podcasts: Show A with four episodes, Show B with one."""
    with memory_db() as session:
        session.add_all(
            [
                Podcast(id=1, name="Show A", slug="show-a", feed_url="https://a/rss"),
                Podcast(id=2, name="Show B", slug="show-b", feed_url="https://b/rss"),
                *[_episode(1, number) for number in STAGES],
                _episode(2, 1),
            ]
        )
        session.commit()
    return memory_db


def _numbers(episodes: list[dict[str, Any]]) -> list[int]:
    return [episode["episode_id"] for episode in episodes]


# --- episodes ------------------------------------------------------------


def test_all_episodes_come_newest_first(db) -> None:
    episodes = database.fetch_db_episodes()

    assert len(episodes) == 5
    assert episodes[0]["published_date"] == "2024-04-10T07:00:00"


def test_episode_dictionary_names_its_podcast(db) -> None:
    episode = database.get_episode_by_number("Show A", 3)

    assert episode["podcast"] == "Show A"
    assert episode["uuid"] == "p1-e3"
    assert episode["processing_stage"] == "synced"


def test_same_number_in_two_podcasts_are_two_episodes(db) -> None:
    assert database.get_episode_by_number("Show A", 1)["uuid"] == "p1-e1"
    assert database.get_episode_by_number("Show B", 1)["uuid"] == "p2-e1"


def test_unknown_number_or_podcast_gives_none(db) -> None:
    assert database.get_episode_by_number("Show A", 99) is None
    assert database.get_episode_by_number("Nope", 1) is None


def test_episodes_of_one_day(db) -> None:
    assert _numbers(database.get_episode_from_date("2024-02-10")) == [2]


def test_episodes_of_a_range_of_days(db) -> None:
    episodes = database.get_episode_from_date("2024-01-01", days=60)

    assert sorted(_numbers(episodes)) == [1, 1, 2]


def test_no_episode_on_a_day_gives_none(db) -> None:
    assert database.get_episode_from_date("2030-01-01") is None


def test_unreadable_date_gives_none(db) -> None:
    assert database.get_episode_from_date("not a date") is None


def test_update_changes_only_the_given_fields(db) -> None:
    database.update_episode_in_db(
        uuid="p1-e3",
        processing_stage=ProcessingStage.AUDIO_DOWNLOADED,
        audio_file_path="data/Show A/audio/episode_003_titre_3.mp3",
    )

    episode = database.get_episode_by_number("Show A", 3)
    assert episode["processing_stage"] == "audio_downloaded"
    assert episode["audio_file_path"] == "data/Show A/audio/episode_003_titre_3.mp3"
    assert episode["title"] == "Titre 3"


def test_update_touches_one_episode(db) -> None:
    database.update_episode_in_db(uuid="p1-e1", summary_path="https://bucket/s.txt")

    assert database.get_episode_by_number("Show B", 1)["summary_path"] is None


def test_update_without_fields_changes_nothing(db) -> None:
    before = database.get_episode_by_number("Show A", 3)

    database.update_episode_in_db(uuid="p1-e3")

    assert database.get_episode_by_number("Show A", 3) == before


def test_second_episode_with_a_used_number_is_refused(db) -> None:
    with pytest.raises(IntegrityError), database.get_db_session() as session:
        session.add(_episode(1, 1, uuid="other", audio_url="https://audio/other.mp3"))
        session.commit()


# --- podcasts ------------------------------------------------------------


def test_podcast_names_are_sorted(db) -> None:
    assert database.get_podcasts() == ["Show A", "Show B"]


def test_all_podcasts_are_returned(db) -> None:
    assert [podcast.slug for podcast in database.get_all_podcasts()] == [
        "show-a",
        "show-b",
    ]


@pytest.mark.parametrize("typed", ["Show B", "show b", "SHOW-B"])
def test_podcast_is_found_by_name_or_slug_in_any_case(db, typed: str) -> None:
    found = database.get_podcast_by_name_or_slug(typed)

    assert found is not None and found.name == "Show B"


def test_sql_wildcards_in_a_podcast_name_match_nothing(db) -> None:
    assert database.get_podcast_by_name_or_slug("show%") is None
    assert database.get_podcast_by_name_or_slug("show__") is None


def test_podcast_by_id(db) -> None:
    assert database.get_podcast_by_id(2).name == "Show B"
    assert database.get_podcast_by_id(99) is None


def test_created_podcast_can_be_found(db) -> None:
    created = database.create_podcast("Show C", "show-c", "https://c/rss")

    assert created.id is not None
    assert database.get_podcast_by_name_or_slug("show-c").name == "Show C"


def test_podcast_with_a_used_name_is_refused(db) -> None:
    with pytest.raises(IntegrityError):
        database.create_podcast("Show A", "another-slug", "https://x/rss")


def test_database_without_podcasts_gives_an_empty_list(memory_db) -> None:
    assert database.get_podcasts() == []


def test_session_rolls_back_and_reraises_on_error(db) -> None:
    with (
        pytest.raises(RuntimeError, match="boom"),
        database.get_db_session() as session,
    ):
        session.add(Podcast(name="Ghost", slug="ghost", feed_url="https://g/rss"))
        session.flush()
        raise RuntimeError("boom")

    assert "Ghost" not in database.get_podcasts()


# --- podcast lookup of the MCP tools -------------------------------------


def test_lookup_reads_podcasts_from_the_database(db) -> None:
    assert load_podcasts() == [("Show A", "show-a"), ("Show B", "show-b")]
    assert resolve_podcast("show-b").name == "Show B"


def test_podcast_overview_counts_episodes(db) -> None:
    from importlib import import_module

    overview = import_module("src.mcp.tools.list_podcasts").podcasts_overview()

    assert overview == [
        {"name": "Show A", "slug": "show-a", "episode_count": 4},
        {"name": "Show B", "slug": "show-b", "episode_count": 1},
    ]


# --- episode selection of the pipeline -----------------------------------


def test_pipeline_skips_embedded_and_failed_episodes(db) -> None:
    assert _numbers(filter_episode(podcast_id=1, limit=10)) == [4, 3]


def test_pipeline_takes_the_newest_episodes_up_to_the_limit(db) -> None:
    assert _numbers(filter_episode(podcast_id=1, limit=1)) == [4]


def test_pipeline_default_limit_applies_without_arguments(db) -> None:
    assert _numbers(filter_episode(podcast_id=1)) == [4, 3]


def test_pipeline_force_takes_every_stage(db) -> None:
    assert _numbers(filter_episode(podcast_id=1, limit=10, force=True)) == [4, 3, 2, 1]


def test_pipeline_selects_requested_numbers_of_that_podcast_only(db) -> None:
    assert _numbers(filter_episode(podcast_id=1, episodes_id=[1, 3])) == [3]
    assert _numbers(filter_episode(1, episodes_id=[1, 3], force=True)) == [1, 3]


def test_pipeline_never_takes_another_podcast(db) -> None:
    episodes = filter_episode(podcast_id=2, limit=10, force=True)

    assert [episode["uuid"] for episode in episodes] == ["p2-e1"]
