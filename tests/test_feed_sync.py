"""Tests for RSS parsing and for how the sync recognises an episode."""

from datetime import datetime, timezone

import pytest
import uuid_utils

from src.db.models import Episode, Podcast
from src.ingestion import sync_episodes
from src.ingestion.sync_episodes import (
    parse_duration,
    parse_feed,
    parse_pub_date,
    sync_to_database,
    update_podcast_from_feed,
)

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">
  <channel>
    <title>Show A</title>
    <link>https://show-a.example</link>
    <description>&lt;p&gt;About &lt;b&gt;Show A&lt;/b&gt;&lt;/p&gt;</description>
    <language>fr</language>
    <itunes:image href="https://img.example/show.jpg"/>
    <item>
      <title>Second</title>
      <guid isPermaLink="false">guid-2</guid>
      <link>https://show-a.example/2</link>
      <pubDate>Tue, 08 Dec 2026 16:00:00 +0100</pubDate>
      <itunes:duration>1:26:18</itunes:duration>
      <itunes:image href="https://img.example/2.jpg"/>
      <description>&lt;p&gt;LONG&lt;/p&gt;</description>
      <enclosure url="https://cdn.example/2.mp3" type="audio/mpeg" length="1"/>
    </item>
    <item>
      <title>No audio</title>
      <guid>guid-x</guid>
      <pubDate>Tue, 01 Dec 2026 15:00:00 GMT</pubDate>
    </item>
    <item>
      <title>First</title>
      <pubDate>Tue, 01 Dec 2026 15:00:00 GMT</pubDate>
      <enclosure url="https://cdn.example/1.mp3" type="audio/mpeg" length="1"/>
    </item>
  </channel>
</rss>
""".replace("LONG", "mot " * 600)


# --- field parsing -------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("1:26:18", 5178),
        ("59:02", 3542),
        ("3600", 3600),
        ("01:00:00.5", 3600),
        ("", None),
        ("soon", None),
        ("1:2:3:4", None),
        ("-5", None),
    ],
)
def test_duration_is_read_as_seconds(text: str, seconds: int | None) -> None:
    assert parse_duration(text) == seconds


def test_publication_date_is_converted_to_utc() -> None:
    assert parse_pub_date("Tue, 08 Dec 2026 16:00:00 +0100") == datetime(
        2026, 12, 8, 15, 0, tzinfo=timezone.utc
    )


def test_publication_date_without_a_zone_is_read_as_utc() -> None:
    assert parse_pub_date("Tue, 01 Dec 2026 15:00:00 -0000") == datetime(
        2026, 12, 1, 15, 0, tzinfo=timezone.utc
    )


@pytest.mark.parametrize("text", ["", "yesterday"])
def test_unreadable_publication_date_gives_none(text: str) -> None:
    assert parse_pub_date(text) is None


# --- feed parsing --------------------------------------------------------


def test_channel_data_is_read_from_the_feed() -> None:
    channel, _ = parse_feed(FEED)

    assert channel == {
        "name": "Show A",
        "description": "About Show A",
        "image_url": "https://img.example/show.jpg",
        "language": "fr",
    }


def test_items_come_oldest_first_and_unusable_ones_are_left_out() -> None:
    _, episodes = parse_feed(FEED)

    assert [episode["title"] for episode in episodes] == ["First", "Second"]


def test_item_fields_are_read() -> None:
    second = parse_feed(FEED)[1][1]

    assert second["guid"] == "guid-2"
    assert second["audio_url"] == "https://cdn.example/2.mp3"
    assert second["link"] == "https://show-a.example/2"
    assert second["image_url"] == "https://img.example/2.jpg"
    assert second["audio_duration_seconds"] == 5178
    assert second["date"] == datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc)
    assert second["podcast"] == "Show A"


def test_description_is_kept_whole_without_markup() -> None:
    description = parse_feed(FEED)[1][1]["description"]

    assert "<p>" not in description
    assert len(description) > 2000


def test_item_without_a_guid_is_identified_by_its_audio_url() -> None:
    first = parse_feed(FEED)[1][0]

    assert first["guid"] == "https://cdn.example/1.mp3"
    assert (first["link"], first["image_url"], first["audio_duration_seconds"]) == (
        None,
        None,
        None,
    )


def test_each_item_gets_its_own_uuid() -> None:
    _, episodes = parse_feed(FEED)

    assert len({episode["uuid"] for episode in episodes}) == 2


def test_document_without_a_channel_title_gives_nothing() -> None:
    assert parse_feed("<rss><channel></channel></rss>") == ({}, [])
    assert parse_feed("<html/>") == ({}, [])


def test_feed_that_cannot_be_downloaded_gives_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(url: str, timeout: int):
        raise sync_episodes.requests.ConnectionError("down")

    monkeypatch.setattr(sync_episodes.requests, "get", refuse)

    assert sync_episodes.fetch_feed("https://a/rss") == ({}, [])
    assert sync_episodes.fetch_podcast_episodes("https://a/rss") == []


def test_empty_feed_url_is_refused() -> None:
    with pytest.raises(ValueError, match="feed_url is required"):
        sync_episodes.fetch_feed("")


# --- sync ----------------------------------------------------------------


@pytest.fixture
def db(memory_db):
    """One podcast, no episode."""
    with memory_db() as session:
        session.add(Podcast(id=1, name="Show A", slug="show-a", feed_url="https://a"))
        session.commit()
    return memory_db


def item(number: int, **fields) -> dict:
    return {
        "uuid": str(uuid_utils.uuid7()),
        "episode_id": number,
        "guid": f"guid-{number}",
        "title": f"Episode {number}",
        "date": datetime(2026, 1, number, tzinfo=timezone.utc),
        "audio_url": f"https://cdn.example/{number}.mp3",
        **fields,
    }


def stored(db) -> list[Episode]:
    with db() as session:
        return session.query(Episode).order_by(Episode.episode_id).all()


def test_feed_fields_are_stored_on_a_new_episode(db) -> None:
    sync_to_database(
        [
            item(
                1,
                link="https://a/1",
                image_url="https://img/1.jpg",
                audio_duration_seconds=90,
                description="Notes",
            )
        ],
        podcast_id=1,
    )

    (episode,) = stored(db)
    assert (episode.guid, episode.link, episode.image_url) == (
        "guid-1",
        "https://a/1",
        "https://img/1.jpg",
    )
    assert (episode.audio_duration_seconds, episode.description) == (90, "Notes")
    assert episode.published_date == datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_changed_audio_url_does_not_add_the_episode_again(db) -> None:
    sync_to_database([item(1)], podcast_id=1)

    stats = sync_to_database(
        [item(1, audio_url="https://new-host.example/1.mp3")], podcast_id=1
    )

    assert (stats["added"], stats["updated"], stats["skipped"]) == (0, 1, 0)
    (episode,) = stored(db)
    assert episode.audio_url == "https://new-host.example/1.mp3"


def test_changed_guid_with_the_same_audio_url_adopts_the_new_guid(db) -> None:
    sync_to_database([item(1)], podcast_id=1)

    stats = sync_to_database([item(1, guid="guid-from-new-host")], podcast_id=1)

    assert (stats["added"], stats["updated"]) == (0, 1)
    assert [episode.guid for episode in stored(db)] == ["guid-from-new-host"]


def test_resync_fills_fields_the_first_sync_did_not_have(db) -> None:
    sync_to_database([item(1)], podcast_id=1)

    sync_to_database([item(1, audio_duration_seconds=120)], podcast_id=1)

    assert stored(db)[0].audio_duration_seconds == 120


def test_resync_never_erases_or_renames(db) -> None:
    sync_to_database([item(1, audio_duration_seconds=120)], podcast_id=1)

    stats = sync_to_database([item(1, title="Renamed")], podcast_id=1)

    (episode,) = stored(db)
    assert stats["skipped"] == 1
    # The audio file name is built from the title: it stays.
    assert (episode.title, episode.audio_duration_seconds) == ("Episode 1", 120)


def test_dry_run_writes_nothing(db) -> None:
    stats = sync_to_database([item(1), item(2)], podcast_id=1, dry_run=True)

    assert stats["added"] == 2
    assert stored(db) == []


def test_no_episode_gives_empty_statistics(db) -> None:
    assert sync_to_database([], podcast_id=1) == {
        "processed": 0,
        "added": 0,
        "updated": 0,
        "skipped": 0,
        "errors": 0,
    }


def test_episode_that_cannot_be_stored_is_counted_and_the_rest_goes_on(db) -> None:
    naive = item(1, date=datetime(2026, 1, 1))

    stats = sync_to_database([naive, item(2)], podcast_id=1)

    assert (stats["added"], stats["errors"]) == (1, 1)
    assert [episode.guid for episode in stored(db)] == ["guid-2"]


def test_podcast_takes_its_description_image_and_language_from_the_feed(db) -> None:
    update_podcast_from_feed(
        1, {"description": "About", "image_url": "https://img/s.jpg", "language": "fr"}
    )
    # A feed that stops giving a value does not erase the stored one.
    update_podcast_from_feed(1, {"description": None, "language": "en"})
    update_podcast_from_feed(1, {})

    with db() as session:
        podcast = session.get(Podcast, 1)
        assert (podcast.description, podcast.image_url, podcast.language) == (
            "About",
            "https://img/s.jpg",
            "en",
        )
