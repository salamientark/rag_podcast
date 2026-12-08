#!/usr/bin/env python3
"""Read a podcast's RSS feed and keep its episodes in the database in step.

Run through the CLI: `uv run -m src.ingestion --podcast <name-or-slug>`.
"""

import math
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Optional

import requests
import uuid_utils as uuid
from bs4 import BeautifulSoup
from bs4.element import Tag
from sqlalchemy.orm import Session

from src.db import Episode, Podcast, ProcessingStage, get_db_session
from src.ingestion.episode_numbering import assign_episode_number
from src.logger import log_function, setup_logging

# Init logger
logger = setup_logging(logger_name="sync_episodes", log_file="logs/sync_episodes.log")

# Feed columns of an episode that follow the feed on every sync. The title is
# not one of them: the audio file name is built from it.
REFRESHED_FIELDS = ("guid", "audio_url", "link", "image_url", "audio_duration_seconds")

# Longest `itunes:duration` taken as true: one week. Anything above is a typo
# or garbage, and it keeps the value far inside a 32-bit Postgres Integer.
MAX_DURATION_SECONDS = 7 * 24 * 3600

# Zone names `email.utils` reads itself (RFC 822 and the US zones).
RFC822_ZONES = frozenset(
    {"UT", "UTC", "GMT", "Z", "AST", "ADT", "EST", "EDT", "CST", "CDT"}
    | {"MST", "MDT", "PST", "PDT"}
)
# European abbreviations seen in French and European feeds, as offsets.
EXTRA_ZONE_OFFSETS = {
    "WET": "+0000",
    "WEST": "+0100",
    "BST": "+0100",
    "CET": "+0100",
    "CEST": "+0200",
    "EET": "+0200",
    "EEST": "+0300",
}


def _with_known_zone(text: str) -> str:
    """Replace a European zone abbreviation the email parser ignores.

    `email.utils` knows only UT/GMT/Z and the US zones; any other named zone
    would be read as UTC without a word. A trailing alphabetic token that is
    neither is logged as a warning and left for the parser to drop.

    Args:
        text: An RFC 822 date, already stripped.

    Returns:
        The same date, with a known abbreviation turned into its offset.
    """
    head, _, zone = text.rpartition(" ")
    if not head or not zone.isalpha():
        return text
    upper = zone.upper()
    if upper in EXTRA_ZONE_OFFSETS:
        return f"{head} {EXTRA_ZONE_OFFSETS[upper]}"
    if upper not in RFC822_ZONES:
        logger.warning(f"Unknown time zone '{zone}' in pubDate '{text}': read as UTC")
    return text


def parse_pub_date(text: str) -> datetime | None:
    """Read an RSS `pubDate` as a UTC datetime.

    Args:
        text: An RFC 822 date, for example `Tue, 01 Dec 2026 15:00:00 GMT`.

    Returns:
        The same instant in UTC, or None when the text is not a date. A date
        without a zone, or with a zone name not recognised, is read as UTC
        (the latter with a warning). CET, CEST, WET, WEST, EET, EEST and BST
        are understood on top of the RFC 822 names.
    """
    try:
        parsed = parsedate_to_datetime(_with_known_zone(text.strip()))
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
        The duration in whole seconds, or None when the text is not one, is
        negative, not finite, or longer than `MAX_DURATION_SECONDS`.
    """
    parts = text.strip().split(":")
    if not 1 <= len(parts) <= 3:
        return None
    try:
        numbers = [float(part) for part in parts]
    except ValueError:
        return None
    if any(not math.isfinite(number) or number < 0 for number in numbers):
        return None
    seconds = 0.0
    for number in numbers:
        seconds = seconds * 60 + number
    if seconds > MAX_DURATION_SECONDS:
        return None
    return int(seconds)


def _children(parent: Tag, name: str, prefix: str | None = None) -> Iterator[Tag]:
    """Yield the direct children named `name` with exactly that prefix.

    The XML parser gives `<itunes:title>` the name `title`; a plain lookup
    by name would take it for `<title>`. `prefix=None` means un-prefixed.
    """
    for tag in parent.find_all(True, recursive=False):
        if tag.name == name and (tag.prefix or None) == prefix:
            yield tag


def _child(parent: Tag, name: str, prefix: str | None = None) -> Tag | None:
    """Return the first direct child matching `_children`, or None."""
    return next(_children(parent, name, prefix), None)


def _text(parent: Tag, name: str, prefix: str | None = None) -> str | None:
    """Return the stripped text of a direct child tag, or None when empty."""
    tag = _child(parent, name, prefix)
    if tag is None:
        return None
    return tag.get_text(strip=True) or None


def _image_url(parent: Tag) -> str | None:
    """Return the cover image of a channel or an item (`itunes:image`)."""
    tag = _child(parent, "image", "itunes")
    if tag is not None and tag.get("href"):
        return tag["href"]
    return None


def _plain_text(html: str | None) -> str | None:
    """Strip the markup of a feed description, keeping all of its text."""
    if not html:
        return None
    return BeautifulSoup(html, "html.parser").get_text().strip() or None


def _optional(item: Tag, column: str, read: Callable[[Tag], Any]) -> Any:
    """Read one optional item field; a field that fails to parse becomes None.

    An optional field never costs the item, and never the whole feed.
    """
    try:
        return read(item)
    except Exception as e:
        logger.warning(f"Feed item field '{column}' unreadable, left empty: {e}")
        return None


def _optional_fields(item: Tag) -> dict[str, Any]:
    """Read the optional fields of an item: description, link, image, duration."""
    readers: dict[str, Callable[[Tag], Any]] = {
        "description": lambda tag: _plain_text(_text(tag, "description")),
        "link": lambda tag: _text(tag, "link"),
        "image_url": _image_url,
        "audio_duration_seconds": lambda tag: parse_duration(
            _text(tag, "duration", "itunes") or ""
        ),
    }
    return {column: _optional(item, column, read) for column, read in readers.items()}


def _mp3_enclosure(item: Tag) -> Tag | None:
    """Return the item's first un-prefixed `<enclosure type="audio/mpeg">`."""
    for enclosure in _children(item, "enclosure"):
        if enclosure.get("type") == "audio/mpeg":
            return enclosure
    return None


def _parse_item(item: Tag, position: int, podcast_name: str) -> dict[str, Any] | None:
    """Turn one RSS `<item>` into an episode dictionary.

    Returns:
        The dictionary, or None when the item has no title, no readable date
        or no MP3 enclosure with a URL. An optional field that cannot be read
        is None.
    """
    title = _text(item, "title")
    published = parse_pub_date(_text(item, "pubDate") or "")
    enclosure = _mp3_enclosure(item)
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
        **_optional_fields(item),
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
    channel_tag = next(
        (tag for tag in soup.find_all("channel") if not tag.prefix), None
    )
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
    for index, item in enumerate(reversed(list(_children(channel_tag, "item")))):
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
    logger.info(f"Found {len(episodes)} episodes.")
    return channel, episodes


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
    episodes.sort(key=lambda x: x["date"], reverse=False)

    if not full_sync and days_back > 0:
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=days_back)
        episodes = [ep for ep in episodes if ep["date"] >= cutoff_date]
        logger.info(f"Filtered to {len(episodes)} episodes from last {days_back} days")

    if limit and limit > 0:
        if not full_sync:
            episodes = episodes[-limit:]  # the most recent, still oldest first
            logger.info(
                f"Limited to {limit} most recent episodes (processed chronologically)"
            )
        else:
            episodes = episodes[:limit]
            logger.info(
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


@dataclass
class _KnownEpisodes:
    """What the podcast holds, kept in step with the database during one run.

    Attributes:
        by_guid: Stored episodes by guid.
        by_url: Stored episodes by audio URL.
        numbered: Publication date of every episode number taken.
        feed_guids: Every guid of the episodes being synced.
        handled_guids: Guids already dealt with in this run.
    """

    by_guid: dict[str, Episode]
    by_url: dict[str, Episode]
    numbered: dict[int, datetime]
    feed_guids: frozenset[str]
    handled_guids: set[str] = field(default_factory=set)

    def match(self, guid: str, audio_url: str) -> Episode | None:
        """Return the stored episode a feed item stands for, if any.

        The guid wins. The audio URL is a fallback for an episode whose guid
        changed (a feed moved to another host), so it only counts when the
        row it finds has a guid this feed no longer carries: a row whose guid
        is still in the feed belongs to that other item.
        """
        known = self.by_guid.get(guid)
        if known is not None:
            return known
        known = self.by_url.get(audio_url)
        if known is not None and known.guid not in self.feed_guids:
            return known
        return None

    def remember(self, row: Episode, old_guid: str, old_url: str) -> None:
        """Index `row` under its current keys, dropping the ones it left."""
        if old_guid != row.guid and self.by_guid.get(old_guid) is row:
            del self.by_guid[old_guid]
        if old_url != row.audio_url and self.by_url.get(old_url) is row:
            del self.by_url[old_url]
        self.by_guid[row.guid] = row
        self.by_url[row.audio_url] = row


def _feed_guid(episode_data: dict[str, Any]) -> str:
    """Return the guid of a feed item, the audio URL when it has none."""
    return episode_data.get("guid") or episode_data["audio_url"]


def _load_known(
    session: Session, podcast_id: int, episodes: list[dict[str, Any]]
) -> _KnownEpisodes:
    """Read what the podcast already holds, in one query."""
    rows = session.query(Episode).filter_by(podcast_id=podcast_id).all()
    return _KnownEpisodes(
        by_guid={row.guid: row for row in rows},
        by_url={row.audio_url: row for row in rows},
        numbered={row.episode_id: row.published_date for row in rows},
        feed_guids=frozenset(_feed_guid(episode) for episode in episodes),
    )


def _sync_one(
    session: Session,
    episode_data: dict[str, Any],
    podcast_id: int,
    known: _KnownEpisodes,
) -> str:
    """Add, refresh or skip one feed item.

    Returns:
        The statistic it counts for: `added`, `updated` or `skipped`.
    """
    audio_url = episode_data["audio_url"]
    guid = _feed_guid(episode_data)
    feed_values = {**episode_data, "guid": guid}

    if guid in known.handled_guids:
        logger.warning(f"Guid '{guid}' appears twice in the feed: later item skipped")
        return "skipped"
    known.handled_guids.add(guid)

    row = known.match(guid, audio_url)
    if row is not None:
        old_guid, old_url = row.guid, row.audio_url
        changed = _refresh_from_feed(row, feed_values)
        if changed:
            session.commit()
        known.remember(row, old_guid, old_url)
        return "updated" if changed else "skipped"

    owner = known.by_url.get(audio_url)
    if owner is not None:
        logger.warning(
            f"Guid '{guid}' shares its audio URL with guid '{owner.guid}': skipped"
        )
        return "skipped"

    # The feed position is only a preference: existing numbers are never
    # reused or reordered (see episode_numbering).
    number = assign_episode_number(
        episode_data["episode_id"], episode_data["date"], known.numbered
    )
    episode = _new_episode(feed_values, podcast_id, number)
    session.add(episode)
    session.commit()
    known.remember(episode, guid, audio_url)
    known.numbered[number] = episode_data["date"]
    print(
        f'  ✓ Added as ID {number}: "{episode_data["title"][:50]}..." ({episode_data["date"].strftime("%Y-%m-%d")})'
    )
    logger.info(f"Added episode ID {number}: {episode_data['title']}")
    return "added"


@log_function(logger_name="sync_episodes", log_execution_time=True)
def sync_to_database(
    episodes: list[dict[str, Any]], podcast_id: int, dry_run: bool = False
) -> dict[str, int]:
    """Persist parsed podcast episodes to the database, or show them in a dry run.

    Episodes are processed in the given order (oldest first). An episode the
    podcast already has is not added again: its guid, audio URL, link, image
    and duration are brought in line with the feed. It is recognised by its
    guid, or else by its audio URL when the stored row's guid is no longer
    in the feed. Within one feed, a later item repeating a guid, or carrying
    the audio URL of an episode another item of the feed owns, is skipped
    with a warning, so re-runs never flip a row between two items. A new
    episode keeps the number the feed gives it unless that number is taken
    or would break date order inside the podcast; it then takes the number
    after the highest one, so existing numbers never change.

    Args:
        episodes: Episode dictionaries with `uuid`, `guid` (the audio URL is
            used when missing), `episode_id` (preferred number), `title`,
            `date` and `audio_url`; optionally `description`, `link`,
            `image_url` and `audio_duration_seconds`.
        podcast_id: The podcast the episodes belong to.
        dry_run: If True, print what would be done and write nothing.

    Returns:
        Statistics: `processed` (items inspected), `added`, `updated`
        (existing episodes whose feed fields changed), `skipped` (existing
        episodes left as they were, and items skipped as duplicates) and
        `errors` (items that failed).
    """
    if not episodes:
        print("No episodes to process")
        return {"processed": 0, "added": 0, "updated": 0, "skipped": 0, "errors": 0}

    print(f"Processing {len(episodes)} episodes (chronological order: oldest first)...")

    if dry_run:
        return _print_dry_run(episodes)

    stats = {"processed": 0, "added": 0, "updated": 0, "skipped": 0, "errors": 0}

    with get_db_session() as session:
        known = _load_known(session, podcast_id, episodes)
        for episode_data in episodes:
            stats["processed"] += 1
            try:
                stats[_sync_one(session, episode_data, podcast_id, known)] += 1
            except Exception as e:
                session.rollback()
                print(f'  ✗ Error: "{episode_data["title"][:50]}..." - {e}')
                logger.error(f"Error processing episode '{episode_data['title']}': {e}")
                stats["errors"] += 1

    return stats
