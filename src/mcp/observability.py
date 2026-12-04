"""Error reporting for the MCP server.

Tools catch their exceptions and log them (the client only gets a masked
message, see `mask_error_details` in `config.py`). Sentry's logging
integration, which is not on by default, turns every ERROR log record into an
event, so those failures reach someone without anyone reading `fly logs`.
"""

import logging
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

import sentry_sdk
from sentry_sdk.integrations.logging import LoggingIntegration

DEFAULT_ENVIRONMENT = "production"

# What an event may carry besides the exception and its stack. The SDK
# collects all of this by default; here it would be the questions asked, the
# transcripts returned, the bearer token and the SQL parameters.
DATA_COLLECTION: Mapping[str, Any] = MappingProxyType(
    {
        "user_info": False,
        "cookies": {"mode": "off"},
        "http_headers": {"request": {"mode": "off"}},
        "http_bodies": [],
        "url_query_params": {"mode": "off"},
        "mcp": {"inputs": False, "outputs": False},
        "gen_ai": {"inputs": False, "outputs": False},
        "database_query_data": False,
        # Local variables of each frame: a failing tool holds its question.
        "stack_frame_variables": False,
    }
)

logger = logging.getLogger(__name__)


def init_sentry(dsn: str | None, environment: str | None = None) -> bool:
    """Start Sentry error reporting when a DSN is configured.

    Args:
        dsn: Sentry DSN, usually `SENTRY_DSN`. None or blank disables reporting.
        environment: Environment tag, usually `SENTRY_ENVIRONMENT`.

    Returns:
        True if the SDK was started, False if reporting is disabled.
    """
    if not dsn or not dsn.strip():
        logger.info("SENTRY_DSN is not set: error reporting is disabled")
        return False
    sentry_sdk.init(
        dsn=dsn.strip(),
        environment=environment or DEFAULT_ENVIRONMENT,
        data_collection=dict(DATA_COLLECTION),
        # ERROR log records become events: that is how a tool failure, caught
        # and logged by the tool, gets reported. Nothing else from the logs
        # is sent (no Sentry logs, no breadcrumbs): ask_podcast logs the
        # start of each question at INFO.
        integrations=[
            LoggingIntegration(
                level=None, event_level=logging.ERROR, breadcrumb_level=None
            )
        ],
        max_breadcrumbs=0,
        # Errors only: no performance tracing.
        traces_sample_rate=0.0,
    )
    logger.info("Sentry error reporting enabled")
    return True
