"""Podcast name resolution shared by the MCP tools.

The list of podcasts lives in the database, not in the code: a podcast added
with a new RSS feed is usable by every tool as soon as it is synced.
"""

import logging
from dataclasses import dataclass

from src.db import Podcast, get_db_session

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PodcastLookup:
    """Result of resolving what a client typed into a known podcast.

    Attributes:
        name: Canonical podcast name, or None when nothing matched.
        error: Message to return to the client when `name` is None.
    """

    name: str | None
    error: str | None = None


def load_podcasts() -> list[tuple[str, str]]:
    """Read every podcast's name and slug from the database.

    Returns:
        `(name, slug)` pairs, sorted by name.

    Raises:
        SQLAlchemyError: If the database cannot be read. It is not turned into
            an empty list: "no podcast" and "database down" must not look alike.
    """
    with get_db_session() as session:
        rows = session.query(Podcast.name, Podcast.slug).order_by(Podcast.name).all()
    return [(name, slug) for name, slug in rows]


def resolve_podcast(identifier: str | None) -> PodcastLookup:
    """Turn a podcast name or slug into the canonical name stored in the database.

    Args:
        identifier: Podcast name or slug, in any case, as given by the client.

    Returns:
        A lookup with `name` set on success. On failure `error` lists the
        podcasts the client can use.

    Raises:
        SQLAlchemyError: If the database cannot be read.
    """
    wanted = (identifier or "").strip()
    podcasts = load_podcasts()

    for name, slug in podcasts:
        if wanted and wanted.lower() in (name.lower(), (slug or "").lower()):
            return PodcastLookup(name=name)

    available = " | ".join(name for name, _ in podcasts) or "(aucun)"
    logger.info(f"Unknown podcast {wanted!r}; available: {available}")
    return PodcastLookup(
        name=None,
        error=f"Podcast '{wanted}' non trouvé. Podcasts disponibles: {available}.",
    )
