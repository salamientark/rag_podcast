#!/usr/bin/env python3
"""
RSS Feed to Database Sync Script - Optimized Version

Based on successful simple testing. Fast and reliable.

Usage:
    uv run -m src.ingestion --podcast rdv-tech              # Sync using podcast slug
    uv run -m src.ingestion --podcast "Le rendez-vous Tech" # Sync using podcast name
    uv run -m src.ingestion --podcast rdv-tech --full-sync  # Sync all episodes
    uv run -m src.ingestion --podcast rdv-tech --limit 5    # Sync 5 episodes
    uv run -m src.ingestion --podcast rdv-tech --dry-run    # Test mode (very fast)
"""

import logging
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Optional

import requests
import uuid_utils as uuid
from bs4 import BeautifulSoup
from bs4.element import Tag

from src.db import Episode, Podcast, ProcessingStage, get_db_session
from src.ingestion.episode_numbering import assign_episode_number
from src.logger import log_function, setup_logging

# Init logger
logger = setup_logging(logger_name="sync_episodes", log_file="logs/sync_episodes.log")

# Feed columns of an episode that follow the feed on every sync. The title is
# not one of them: the audio file name is built from it.
REFRESHED_FIELDS = (
    "guid",
    "audio_url",
    "link",
    "image_url",
    "audio_duration_seconds",
)


def parse_pub_date(text: str) -> datetime | None:
    """Read an RSS `pubDate` as a UTC datetime.

    Args:
        text: An RFC 822 date, for example `Tue, 01 Dec 2026 15:00:00 GMT`.

    Returns:
        The same instant in UTC, or None when the text is not a date. A date
        without a zone is read as UTC.
    """
    try:
        parsed = parsedate_to_datetime(text.strip())
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def parse_duration(text: str) -> int | None:
    """Read an `itunes:duration` as a number of seconds.

    Args:
        text: `H:MM:SS`, `MM:SS` or a plain number of seconds.

    Returns:
        The duration in whole seconds, or None when the text is not one.
    """
    parts = text.strip().split(":")
    if not 1 <= len(parts) <= 3:
        return None
    try:
        numbers = [float(part) for part in parts]
    except ValueError:
        return None
    if any(number < 0 for number in numbers):
        return None
    seconds = 0.0
    for number in numbers:
        seconds = seconds * 60 + number
    return int(seconds)


def _text(parent: Tag, name: str) -> str | None:
    """Return the stripped text of a direct child tag, or None when empty."""
    tag = parent.find(name, recursive=False)
    if tag is None:
        return None
    return tag.get_text(strip=True) or None


def _image_url(parent: Tag) -> str | None:
    """Return the cover image of a channel or an item (`itunes:image`)."""
    tag = parent.find("itunes:image", recursive=False)
    if tag is not None and tag.get("href"):
        return tag["href"]
    return None


def _plain_text(html: str | None) -> str | None:
    """Strip the markup of a feed description, keeping all of its text."""
    if not html:
        return None
    return BeautifulSoup(html, "html.parser").get_text().strip() or None


def _parse_item(item: Tag, position: int, podcast_name: str) -> dict[str, Any] | None:
    """Turn one RSS `<item>` into an episode dictionary.

    Returns:
        The dictionary, or None when the item has no title, no readable date
        or no MP3 enclosure.
    """
    title = _text(item, "title")
    published = parse_pub_date(_text(item, "pubDate") or "")
    enclosure = item.find("enclosure", type="audio/mpeg")
    if not title or published is None or enclosure is None:
        return None
    audio_url = enclosure.get("url")
    if not audio_url:
        return None

    return {
        "uuid": str(uuid.uuid7()),
        "podcast": podcast_name,
        "episode_id": position,
        # A feed may omit the guid: the audio URL then identifies the item.
        "guid": _text(item, "guid") or audio_url,
        "title": title,
        "date": published,
        "audio_url": audio_url,
        "description": _plain_text(_text(item, "description")),
        "link": _text(item, "link"),
        "image_url": _image_url(item),
        "audio_duration_seconds": parse_duration(_text(item, "itunes:duration") or ""),
    }


def parse_feed(content: bytes | str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Parse an RSS document into its channel data and its episodes.

    Args:
        content: The RSS XML.

    Returns:
        `(channel, episodes)`. `channel` has `name`, `description`,
        `image_url` and `language`. `episodes` is oldest first; each has
        `uuid` (a new UUID7), `podcast`, `episode_id` (position in the feed,
        starting at 1), `guid`, `title`, `date` (UTC), `audio_url`,
        `description`, `link`, `image_url` and `audio_duration_seconds`.
        Both are empty when the document has no channel title.
    """
    soup = BeautifulSoup(content, "xml")
    channel_tag = soup.find("channel")
    name = _text(channel_tag, "title") if channel_tag else None
    if not name:
        return {}, []

    channel = {
        "name": name,
        "description": _plain_text(_text(channel_tag, "description")),
        "image_url": _image_url(channel_tag),
        "language": _text(channel_tag, "language"),
    }
    episodes = []
    for index, item in enumerate(reversed(channel_tag.find_all("item"))):
        episode = _parse_item(item, index + 1, name)
        if episode is None:
            logger.error(f"Feed item {index + 1} of '{name}' skipped: missing field")
            continue
        episodes.append(episode)
    return channel, episodes


@log_function(logger_name="sync_episodes", log_execution_time=True)
def fetch_feed(feed_url: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Download an RSS feed and parse it (see `parse_feed`).

    Args:
        feed_url: RSS feed URL.

    Returns:
        `(channel, episodes)`; both empty when the feed cannot be downloaded.

    Raises:
        ValueError: If `feed_url` is empty.
    """
    if not feed_url:
        raise ValueError("feed_url is required")

    logger.info(f"Fetching feed from {feed_url}...")
    try:
        response = requests.get(feed_url, timeout=30)
        response.raise_for_status()
    except requests.RequestException as e:
        logger.error(f"Error fetching feed: {e}")
        return {}, []

    channel, episodes = parse_feed(response.content)
    print(f"Found {len(episodes)} episodes.")
    return channel, episodes


def fetch_podcast_episodes(feed_url: str) -> list[dict[str, Any]]:
    """Download an RSS feed and return its episodes, oldest first.

    Args:
        feed_url: RSS feed URL.

    Returns:
        The episode dictionaries described in `parse_feed`.

    Raises:
        ValueError: If `feed_url` is empty.
    """
    return fetch_feed(feed_url)[1]


def update_podcast_from_feed(podcast_id: int, channel: dict[str, Any]) -> None:
    """Store the feed's description, cover image and language on the podcast.

    A value the feed does not give leaves the stored one alone.

    Args:
        podcast_id: The podcast to update.
        channel: Channel data from `parse_feed`.
    """
    values = {
        column: channel.get(column)
        for column in ("description", "image_url", "language")
        if channel.get(column)
    }
    if not values:
        return
    with get_db_session() as session:
        session.query(Podcast).filter(Podcast.id == podcast_id).update(
            values, synchronize_session=False
        )
        session.commit()


def filter_episodes(
    episodes: list[dict[str, Any]],
    full_sync: bool = False,
    days_back: int = 30,
    limit: Optional[int] = None,
) -> list[dict[str, Any]]:
    """
    Filter and limit episodes based on date range and count.

    Sorts episodes chronologically (oldest first) and applies optional filtering
    by date range and limiting by count. For partial syncs, takes the most recent
    episodes; for full syncs, processes all episodes chronologically.

    Args:
        episodes: List of episode dictionaries from RSS feed
        full_sync: If True, process all episodes; if False, filter by date range
        days_back: Number of days to look back for episodes (ignored if full_sync=True)
        limit: Maximum number of episodes to process (None for no limit)

    Returns:
        Filtered and sorted list of episode dictionaries in chronological order
        (oldest first for consistent database ID assignment)
    """
    # Sort by date (oldest first) for chronological database ID assignment
    episodes.sort(key=lambda x: x["date"], reverse=False)

    # Filter by date if not full sync
    if not full_sync and days_back > 0:
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=days_back)
        episodes = [ep for ep in episodes if ep["date"] >= cutoff_date]
        print(f"Filtered to {len(episodes)} episodes from last {days_back} days")
        # Re-sort after filtering to maintain chronological order
        episodes.sort(key=lambda x: x["date"], reverse=False)

    # Apply limit (take most recent episodes, but still process in chronological order)
    if limit and limit > 0:
        if not full_sync:
            # For partial syncs, take the most recent episodes but process oldest first
            episodes = episodes[-limit:]  # Take last N episodes (most recent)
            print(
                f"Limited to {limit} most recent episodes (processed chronologically)"
            )
        else:
            # For full syncs, process all episodes chronologically
            episodes = episodes[:limit] if len(episodes) > limit else episodes
            print(
                f"Limited to {limit} episodes from the beginning (chronological order)"
            )

    return episodes


def generate_slug(name: str) -> str:
    """Generate a URL-friendly slug from a podcast name."""
    slug = name.lower()
    slug = re.sub(r"[^a-z0-9]+", "-", slug)
    slug = slug.strip("-")
    # Guard against empty slug (e.g., empty input or all special characters)
    if not slug:
        slug = "untitled-podcast"
    return slug


def _refresh_from_feed(episode: Episode, feed_values: dict[str, Any]) -> bool:
    """Copy the refreshed feed fields onto a stored episode.

    A value the feed does not give leaves the stored one alone.

    Returns:
        True when at least one column changed.
    """
    changed = False
    for column in REFRESHED_FIELDS:
        value = feed_values.get(column)
        if value is not None and getattr(episode, column) != value:
            setattr(episode, column, value)
            changed = True
    return changed


def _print_dry_run(episodes: list[dict[str, Any]]) -> dict[str, int]:
    """Print what a sync would add, and return the matching statistics."""
    print("DRY RUN - Episodes that would be processed (oldest to newest):")
    for i, ep in enumerate(episodes, 1):
        print(
            f'  ✓ Would add as ID {i}: "{ep["title"][:60]}..." ({ep["date"].strftime("%Y-%m-%d")})'
        )
        print(f"    URL: {ep['audio_url'][:80]}...")
    return {
        "processed": len(episodes),
        "added": len(episodes),
        "updated": 0,
        "skipped": 0,
        "errors": 0,
    }


def _new_episode(feed_values: dict[str, Any], podcast_id: int, number: int) -> Episode:
    """Build the row of an episode seen in the feed for the first time."""
    return Episode(
        uuid=feed_values["uuid"],
        podcast_id=podcast_id,
        episode_id=number,
        guid=feed_values["guid"],
        title=feed_values["title"],
        published_date=feed_values["date"],
        audio_url=feed_values["audio_url"],
        description=feed_values.get("description"),
        link=feed_values.get("link"),
        image_url=feed_values.get("image_url"),
        audio_duration_seconds=feed_values.get("audio_duration_seconds"),
        processing_stage=ProcessingStage.SYNCED,
    )


@log_function(logger_name="sync_episodes", log_execution_time=True)
def sync_to_database(
    episodes: list[dict[str, Any]], podcast_id: int, dry_run: bool = False
) -> dict[str, int]:
    """
    Persist a list of parsed podcast episodes to the database, optionally performing a dry run.

    Processes episodes in the provided order (chronological: oldest first). An episode the podcast already has, recognised by its guid or else by its audio URL, is not added again: its guid, audio URL, link, image and duration are brought in line with the feed. A new episode keeps the number the feed gives it unless that number is taken or would break date order inside the podcast; it then takes the number after the highest one, so existing numbers never change. In dry-run mode, no database changes are made and a summary of actions is printed.

    Parameters:
        episodes (list[dict[str, Any]]): Episode dictionaries with required keys:
            - uuid: UUID for the episode
            - guid: RSS item id (the audio URL is used when missing)
            - episode_id: Preferred episode number (position in the feed)
            - title: Episode title
            - date: Publication datetime
            - audio_url: URL to the episode audio
          Optional keys:
            - description, link, image_url, audio_duration_seconds
        podcast_id (int): The podcast FK ID to associate episodes with.
        dry_run (bool): If True, print what would be performed without modifying the database.

    Returns:
        dict[str, int]: Statistics for the operation:
            - processed: Number of episodes inspected
            - added: Number of new episodes inserted
            - updated: Number of existing episodes whose feed fields changed
            - skipped: Number of existing episodes left as they were
            - errors: Number of episodes that failed to process
    """
    logger = logging.getLogger("sync_episodes")

    if not episodes:
        print("No episodes to process")
        return {"processed": 0, "added": 0, "updated": 0, "skipped": 0, "errors": 0}

    print(f"Processing {len(episodes)} episodes (chronological order: oldest first)...")

    if dry_run:
        return _print_dry_run(episodes)

    stats = {"processed": 0, "added": 0, "updated": 0, "skipped": 0, "errors": 0}

    with get_db_session() as session:
        # One query for what the podcast already has, instead of one per episode.
        rows = session.query(Episode).filter_by(podcast_id=podcast_id).all()
        by_guid = {row.guid: row for row in rows}
        by_url = {row.audio_url: row for row in rows}
        numbered = {row.episode_id: row.published_date for row in rows}

        for episode_data in episodes:
            try:
                audio_url = episode_data["audio_url"]
                guid = episode_data.get("guid") or audio_url
                feed_values = {**episode_data, "guid": guid}
                stats["processed"] += 1

                # Either key is enough: hosts change audio URLs, and a feed
                # moved to another host can come back with new guids.
                known = by_guid.get(guid) or by_url.get(audio_url)
                if known is not None:
                    changed = _refresh_from_feed(known, feed_values)
                    if changed:
                        session.commit()
                    by_guid[known.guid] = known
                    by_url[known.audio_url] = known
                    stats["updated" if changed else "skipped"] += 1
                    continue

                # The feed position is only a preference: existing numbers are
                # never reused or reordered (see episode_numbering).
                episode_number = assign_episode_number(
                    episode_data["episode_id"], episode_data["date"], numbered
                )
                episode = _new_episode(feed_values, podcast_id, episode_number)
                session.add(episode)
                session.commit()
                by_guid[guid] = episode
                by_url[audio_url] = episode
                numbered[episode_number] = episode_data["date"]
                print(
                    f'  ✓ Added as ID {episode_number}: "{episode_data["title"][:50]}..." ({episode_data["date"].strftime("%Y-%m-%d")})'
                )
                stats["added"] += 1
                logger.info(
                    f"Added episode ID {episode_number}: {episode_data['title']}"
                )

            except Exception as e:
                session.rollback()
                print(f'  ✗ Error: "{episode_data["title"][:50]}..." - {e}')
                logger.error(f"Error processing episode '{episode_data['title']}': {e}")
                stats["errors"] += 1

    return stats
