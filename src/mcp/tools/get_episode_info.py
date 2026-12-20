"""MCP tool: `get_episode_info`.

This tool queries the PostgreSQL database to retrieve episode *metadata* (title,
description, duration, link, etc.) for one episode, found by its number in the
podcast or by its publication date.

Important:
- This tool does NOT search within episode content/transcripts.
- For questions about what is said inside episodes, use:
  - `ask_podcast` (with `episode_number` to stay inside one episode)
"""

import json
import logging
from typing import Any

from src.db import get_episode_by_number, get_episode_from_date

from ..config import mcp
from ..podcast_lookup import resolve_podcast
from .list_episodes import parse_date_input

logger = logging.getLogger(__name__)

# What a client may see of an episode. The database row also holds storage
# locations, internal ids and the text of pipeline failures (provider error
# messages can quote URLs and keys): a new column stays private until it is
# added here.
PUBLIC_FIELDS = (
    "podcast",
    "episode_id",
    "title",
    "description",
    "published_date",
    "audio_url",
    "link",
    "image_url",
    "audio_duration_seconds",
    "processing_stage",
)


def public_episode(episode: dict[str, Any]) -> dict[str, Any]:
    """Keep only the fields of an episode that a client may see.

    Args:
        episode: An episode dictionary, as `Episode.to_dict` builds it.

    Returns:
        A new dictionary with the `PUBLIC_FIELDS` the episode has.
    """
    return {field: episode[field] for field in PUBLIC_FIELDS if field in episode}


def get_episode_info_by_date(date_input: str, podcast: str) -> dict[str, Any] | None:
    """Get episode metadata by date and podcast.

    Args:
        date_input: Date string in various formats (YYYY-MM-DD, YYYY-MM-DDTHH:MM:SS, etc.)
        podcast: Canonical podcast name.

    Returns:
        Episode metadata dictionary, or `None` if not found.
    """
    target_date = parse_date_input(date_input)
    if not target_date:
        return None

    query_date = target_date.date().isoformat()
    episodes = get_episode_from_date(query_date) or []

    normalized_podcast = podcast.strip()
    for episode in episodes:
        if episode.get("podcast") == normalized_podcast:
            return episode

    return None


def find_episode(
    podcast: str, date_input: str = "", episode_number: int | None = None
) -> tuple[dict[str, Any] | None, str | None]:
    """Find one episode of a podcast by number, or by date when no number is given.

    Args:
        podcast: Canonical podcast name.
        date_input: Publication date, used only when `episode_number` is None.
        episode_number: The episode's number inside the podcast.

    Returns:
        `(episode, None)` when found, otherwise `(None, message)` where the
        message explains to the client what was not found.
    """
    if episode_number is not None:
        if episode_number < 1:
            return None, "error: episode_number starts at 1."
        episode = get_episode_by_number(podcast, episode_number)
        if episode is None:
            return None, (
                f"error: podcast '{podcast}' has no episode number {episode_number}. "
                "call list_episodes to see the existing numbers."
            )
        return episode, None

    if not (date_input or "").strip():
        return None, "error: give either an episode_number or a date (yyyy-mm-dd)."

    episode = get_episode_info_by_date(date_input, podcast)
    if episode is None:
        return None, (
            f"error: no episode found for date '{date_input}' and podcast '{podcast}'. "
            "please check the date format (yyyy-mm-dd) and try again."
        )
    return episode, None


@mcp.tool()
def get_episode_info(
    date: str = "", podcast: str = "", episode_number: int | None = None
) -> str:
    """Return episode metadata as JSON.

    Args:
        date: Publication date (YYYY-MM-DD and similar). Leave empty when
            `episode_number` is given.
        podcast: Podcast name or slug (see `list_podcasts`).
        episode_number: The episode's number inside the podcast (1 = oldest).
            When given, it is used and `date` is ignored.

    Returns:
        JSON string with episode information (title, description, link, duration, etc.),
        or an error message.
    """
    try:
        lookup = resolve_podcast(podcast)
        if lookup.name is None:
            return lookup.error or "error: unknown podcast."

        episode_info, error = find_episode(lookup.name, date, episode_number)
        if episode_info is None:
            return error or "error: episode not found."

        return json.dumps(public_episode(episode_info), indent=2, ensure_ascii=False)
    except Exception:
        logger.error("Error in get_episode_info", exc_info=True)
        return "error retrieving episode info."
