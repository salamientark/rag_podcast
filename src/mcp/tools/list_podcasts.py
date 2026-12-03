"""MCP tool: `list_podcasts`.

Lists the podcasts stored in the database, so that clients never need a
hardcoded list: a podcast added from a new RSS feed shows up here once synced.
"""

import json
import logging

from sqlalchemy import func

from src.db import Episode, Podcast, get_db_session

from ..config import mcp

logger = logging.getLogger(__name__)


def podcasts_overview() -> list[dict[str, str | int]]:
    """Return every podcast with its slug and episode count, sorted by name."""
    with get_db_session() as session:
        rows = (
            session.query(Podcast.name, Podcast.slug, func.count(Episode.uuid))
            .outerjoin(Episode, Episode.podcast_id == Podcast.id)
            .group_by(Podcast.id)
            .order_by(Podcast.name)
            .all()
        )
    return [
        {"name": name, "slug": slug, "episode_count": count}
        for name, slug, count in rows
    ]


@mcp.tool()
def list_podcasts() -> str:
    """List the podcasts available on this server.

    Returns:
        JSON string with a list of podcasts, each containing 'name', 'slug' and
        'episode_count'. Episode numbers run from 1 to 'episode_count' in each
        podcast. Either the name or the slug is accepted by the other tools.
    """
    try:
        return json.dumps(podcasts_overview(), indent=2, ensure_ascii=False)
    except Exception:
        logger.error("Unexpected error in list_podcasts", exc_info=True)
        return "Une erreur inattendue s'est produite lors de la liste des podcasts."
