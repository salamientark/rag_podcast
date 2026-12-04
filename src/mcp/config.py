import os
from dotenv import load_dotenv
import logging
from src.query.config import QueryConfig
from src.query.service import PodcastQueryService
from .prompts import SERVER_PROMPT
from fastmcp import FastMCP
from fastmcp.server.auth.providers.jwt import JWTVerifier
from starlette.requests import Request
from starlette.responses import JSONResponse

HEALTH_PATH = "/health"

logger = logging.getLogger(__name__)


def load_public_key(path: str | None) -> str:
    """
    Read the PEM public key that verifies the JWT of incoming requests.

    Args:
        path: Location of the PEM file, usually `JWT_PUBLIC_KEY_PATH`.

    Returns:
        The content of the PEM file.

    Raises:
        ValueError: If no path is given.
        FileNotFoundError: If there is no file at `path`.
    """
    if not path:
        raise ValueError("JWT_PUBLIC_KEY_PATH environment variable is not set.")
    try:
        with open(path, "r") as f:
            return f.read()
    except FileNotFoundError:
        logger.error(
            f"Public key file '{path}' not found. JWT authentication will fail."
        )
        raise


# The server cannot exist without its auth, and the tools register on the
# server when they are imported: the key is read here, at import.
load_dotenv()
public_key = load_public_key(os.getenv("JWT_PUBLIC_KEY_PATH"))

auth = JWTVerifier(
    public_key=public_key,
    issuer="urn:notpatrick:client",
    audience="urn:notpatrick:server",
    algorithm="RS256",
)

# Exported MCP instance
mcp = FastMCP(
    name="Rag Podcast Server",
    instructions=SERVER_PROMPT,
    auth=auth,
    # An exception a tool lets through reaches the client as "Error calling
    # tool ...", without its text: database and provider errors carry hosts
    # and SQL. The details are in the server logs.
    mask_error_details=True,
)

# Global configuration
config = QueryConfig()

# Lazy-initialized service (stateless RAG, no conversation memory)
_service_instance = None


def get_query_service() -> PodcastQueryService:
    """Get or create the global stateless PodcastQueryService instance."""
    global _service_instance
    if _service_instance is None:
        logger.info("Initializing stateless PodcastQueryService...")
        _service_instance = PodcastQueryService(config=config)
        logger.info("PodcastQueryService initialized successfully")
    return _service_instance


@mcp.custom_route(HEALTH_PATH, methods=["GET"])
async def health_check(request: Request):
    """Liveness: the process answers. The stores are probed by /health/ready."""
    return JSONResponse({"status": "ok"})


# Registers GET /health/ready on the server, like the tools below.
from . import health  # noqa: E402,F401
from .tools import (  # noqa: E402,F401
    ask_podcast,
    get_episode_info,
    get_episode_summary,
    list_episodes,
    list_podcasts,
)
