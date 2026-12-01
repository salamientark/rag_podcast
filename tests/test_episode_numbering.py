"""Tests for stable per-podcast episode numbers and idempotent Qdrant ids."""

from contextlib import contextmanager
from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from src.db.models import Base, Episode, Podcast
from src.db.point_ids import episode_point_id
from src.ingestion import sync_episodes
from src.ingestion.episode_numbering import assign_episode_number


def day(n: int) -> datetime:
    return datetime(2026, 1, n)


def test_first_episode_of_a_podcast_keeps_its_feed_position() -> None:
    assert assign_episode_number(1, day(1), {}) == 1
    assert assign_episode_number(298, day(1), {}) == 298


def test_free_number_in_date_order_is_kept() -> None:
    assert assign_episode_number(3, day(3), {1: day(1), 2: day(2)}) == 3
    # Older episodes synced after newer ones fill the gap they belong to.
    assert assign_episode_number(2, day(2), {1: day(1), 3: day(3)}) == 2


def test_taken_number_falls_back_to_the_number_after_the_highest() -> None:
    assert assign_episode_number(2, day(9), {1: day(1), 2: day(2), 3: day(3)}) == 4


def test_free_number_that_breaks_date_order_is_not_used() -> None:
    # A truncated feed puts a brand-new episode at position 100 while the
    # podcast already holds 298..300: it must not become "episode 100".
    existing = {298: day(1), 299: day(2), 300: day(3)}
    assert assign_episode_number(100, day(9), existing) == 301


def test_number_below_one_is_rejected() -> None:
    with pytest.raises(ValueError, match="start at 1"):
        assign_episode_number(0, day(1), {})


def test_point_id_is_stable_and_distinct_per_chunk() -> None:
    first = episode_point_id("0190-aaaa", 0)
    assert first == episode_point_id("0190-aaaa", 0)
    assert first != episode_point_id("0190-aaaa", 1)
    assert first != episode_point_id("0190-bbbb", 0)


@pytest.mark.parametrize(("db_uuid", "chunk"), [("", 0), ("0190-aaaa", -1)])
def test_point_id_rejects_bad_input(db_uuid: str, chunk: int) -> None:
    with pytest.raises(ValueError):
        episode_point_id(db_uuid, chunk)


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch):
    """An empty in-memory database with two podcasts, wired into the sync code."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)

    @contextmanager
    def fake_session():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    monkeypatch.setattr(sync_episodes, "get_db_session", fake_session)
    with fake_session() as session:
        session.add_all(
            [
                Podcast(id=1, name="Show A", slug="show-a", feed_url="https://a/rss"),
                Podcast(id=2, name="Show B", slug="show-b", feed_url="https://b/rss"),
            ]
        )
        session.commit()
    return fake_session


def feed_item(number: int, slug: str = "a") -> dict:
    """One parsed RSS item, as `fetch_podcast_episodes` returns it."""
    return {
        "uuid": f"uuid-{slug}-{number}-{datetime.now().timestamp()}",
        "episode_id": number,
        "title": f"Episode {slug} {number}",
        "date": datetime(2026, 1, number),
        "audio_url": f"https://cdn.example/{slug}/{number}.mp3",
    }


def numbers(db, podcast_id: int) -> dict[str, int]:
    with db() as session:
        rows = session.query(Episode).filter_by(podcast_id=podcast_id).all()
        return {row.audio_url.rsplit("/", 1)[-1]: row.episode_id for row in rows}


def test_full_feed_numbers_episodes_in_feed_order(db) -> None:
    stats = sync_episodes.sync_to_database(
        [feed_item(1), feed_item(2), feed_item(3)], podcast_id=1
    )
    assert stats["added"] == 3
    assert numbers(db, 1) == {"1.mp3": 1, "2.mp3": 2, "3.mp3": 3}


def test_resync_adds_nothing_and_keeps_numbers(db) -> None:
    items = [feed_item(1), feed_item(2)]
    sync_episodes.sync_to_database(items, podcast_id=1)
    stats = sync_episodes.sync_to_database([feed_item(1), feed_item(2)], podcast_id=1)
    assert (stats["added"], stats["skipped"]) == (0, 2)
    assert numbers(db, 1) == {"1.mp3": 1, "2.mp3": 2}


def test_truncated_feed_does_not_reuse_an_existing_number(db) -> None:
    sync_episodes.sync_to_database(
        [feed_item(1), feed_item(2), feed_item(3)], podcast_id=1
    )
    # The feed dropped its oldest item: the new episode sits at position 3,
    # which episode "3.mp3" already owns.
    new_item = {**feed_item(4), "episode_id": 3}
    truncated = [
        {**feed_item(2), "episode_id": 1},
        {**feed_item(3), "episode_id": 2},
        new_item,
    ]
    stats = sync_episodes.sync_to_database(truncated, podcast_id=1)
    assert stats["added"] == 1
    assert numbers(db, 1) == {"1.mp3": 1, "2.mp3": 2, "3.mp3": 3, "4.mp3": 4}


def test_each_podcast_has_its_own_numbering(db) -> None:
    sync_episodes.sync_to_database([feed_item(1), feed_item(2)], podcast_id=1)
    sync_episodes.sync_to_database([feed_item(1, slug="b")], podcast_id=2)
    assert numbers(db, 2) == {"1.mp3": 1}


def test_duplicate_item_inside_one_feed_is_added_once(db) -> None:
    stats = sync_episodes.sync_to_database(
        [feed_item(1), {**feed_item(1), "episode_id": 2}], podcast_id=1
    )
    assert (stats["added"], stats["skipped"]) == (1, 1)


def episode_row(uuid: str, number: int, url: str) -> Episode:
    return Episode(
        uuid=uuid,
        podcast_id=1,
        episode_id=number,
        title="t",
        published_date=datetime(2026, 1, 1),
        audio_url=url,
    )


@pytest.mark.parametrize(
    "second",
    [
        episode_row("u2", 1, "https://cdn.example/other.mp3"),  # same number
        episode_row("u2", 2, "https://cdn.example/a.mp3"),  # same audio URL
    ],
)
def test_database_refuses_a_second_episode_with_the_same_key(db, second) -> None:
    with db() as session:
        session.add(episode_row("u1", 1, "https://cdn.example/a.mp3"))
        session.commit()
        session.add(second)
        with pytest.raises(IntegrityError):
            session.commit()
