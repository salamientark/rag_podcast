"""MCP Tool: ask_podcast

Stateless RAG query engine for podcast database.
The agentic behavior (query reformulation, multi-turn reasoning)
is handled by the MCP client (Claude Desktop, Node.js CLI), not by this tool.
"""

import logging

from fastmcp import Context
from src.db import ProcessingStage, get_episode_by_number

from ..config import get_query_service, mcp
from ..podcast_lookup import resolve_podcast

logger = logging.getLogger(__name__)


@mcp.tool("ask_podcast")
async def ask_podcast(
    question: str,
    podcast: str | None = None,
    ctx: Context | None = None,
    episode_number: int | None = None,
) -> str:
    """Ask a question about podcast content.

    This is a stateless RAG tool - each query is independent.
    The MCP client handles conversation context and query reformulation.

    Args:
        question: User's question about podcast content (in French)
        podcast: Optional podcast name or slug to filter results (see `list_podcasts`). If omitted, searches all podcasts.
        ctx: Optional context object provided by MCP (reserve for future use)
        episode_number: Optional number of one episode inside `podcast` (1 = oldest). Restricts the search to that episode; requires `podcast`.

    Returns:
        Relevant information from the podcast database
    """
    try:
        resolved_podcast_name: str | None = None

        if (podcast or "").strip():
            lookup = resolve_podcast(podcast)
            if lookup.name is None:
                return lookup.error or "Podcast inconnu."
            resolved_podcast_name = lookup.name

        if episode_number is not None:
            notice = _episode_filter_notice(resolved_podcast_name, episode_number)
            if notice is not None:
                return notice

        logger.info(
            f"[ask_podcast] Starting query: {question[:50]}... "
            f"(podcast={resolved_podcast_name!r}, episode_number={episode_number})"
        )

        service = get_query_service()
        response = await service.query(
            question, podcast=resolved_podcast_name, episode_number=episode_number
        )

        logger.info(
            f"[ask_podcast] Query completed, response length: {len(str(response))}"
        )
        return str(response)
    except Exception as e:
        logger.error(f"[ask_podcast] Error during query: {e}", exc_info=True)
        raise


def _episode_filter_notice(podcast_name: str | None, episode_number: int) -> str | None:
    """Explain why a search inside one episode cannot run, if it cannot.

    Args:
        podcast_name: Canonical podcast name, or None when the client gave none.
        episode_number: The requested episode number.

    Returns:
        A message for the client, or None when the search can go ahead.
    """
    if podcast_name is None:
        return (
            "Un numéro d'épisode n'a de sens qu'avec son podcast: précisez `podcast` "
            "(voir list_podcasts)."
        )

    episode = get_episode_by_number(podcast_name, episode_number)
    if episode is None:
        return (
            f"Le podcast '{podcast_name}' n'a pas d'épisode numéro {episode_number}. "
            "Appelez list_episodes pour voir les numéros existants."
        )

    if episode["processing_stage"] != ProcessingStage.EMBEDDED.value:
        return (
            f"L'épisode {episode_number} de '{podcast_name}' "
            f'("{episode["title"]}", {episode["published_date"][:10]}) existe mais son '
            "contenu n'est pas encore transcrit et indexé: la recherche dans son contenu "
            "est impossible pour l'instant. get_episode_info donne ses métadonnées."
        )

    return None
