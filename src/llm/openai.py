import os
from dotenv import load_dotenv
from openai import OpenAI, AsyncOpenAI

from src.retry_config import get_provider_max_attempts

# Seconds per attempt. The SDK default is 600 and it retries timeouts, so
# without this a hung call would last attempts x 600 s.
OPENAI_REQUEST_TIMEOUT_SECONDS = 300

_async_client: AsyncOpenAI | None = None
_sync_client: OpenAI | None = None


def _max_retries() -> int:
    """Get the retry count the OpenAI clients are built with.

    The SDK retries connection errors, timeouts, and HTTP 408, 409, 429 and
    5xx with exponential backoff, honouring `retry-after`. Each attempt times
    out after OPENAI_REQUEST_TIMEOUT_SECONDS. A retried request carries no
    idempotency key, so a timeout after the server finished can produce a
    second billed generation. The SDK counts retries after the first call,
    hence the minus one on PROVIDER_MAX_ATTEMPTS (see src.retry_config).

    Returns:
        Number of retries after the first call.

    Raises:
        ValueError: If PROVIDER_MAX_ATTEMPTS is invalid.
    """
    return get_provider_max_attempts() - 1


def init_llm_openai() -> OpenAI | None:
    """
    Initialize OpenAI LLM client.

    Retries transient errors and times out per attempt (see `_max_retries`).

    Returns:
        OpenAI LLM client instance, or None if the key is missing.

    Raises:
        ValueError: If PROVIDER_MAX_ATTEMPTS is invalid.
    """
    # Outside the try: a bad PROVIDER_MAX_ATTEMPTS must not end up as `None`.
    max_retries = _max_retries()
    try:
        env = load_dotenv()
        openai_api_key = os.environ.get("OPENAI_API_KEY")
        if not env or not openai_api_key:
            raise ValueError("OPENAI_API_KEY not found in environment variables.")
        client = OpenAI(
            api_key=openai_api_key,
            max_retries=max_retries,
            timeout=OPENAI_REQUEST_TIMEOUT_SECONDS,
        )
        return client
    except ValueError as e:
        print(f"Environment configuration error: {e}")
        return None
    except (OSError, IOError) as e:
        print(f"Failed to load environment file: {e}")
        return None


def init_llm_openai_async() -> AsyncOpenAI | None:
    """
    Initialize OpenAI LLM client.

    Retries transient errors and times out per attempt (see `_max_retries`).

    Returns:
        OpenAI LLM client instance, or None if the key is missing.

    Raises:
        ValueError: If PROVIDER_MAX_ATTEMPTS is invalid.
    """
    # Outside the try: a bad PROVIDER_MAX_ATTEMPTS must not end up as `None`.
    max_retries = _max_retries()
    try:
        env = load_dotenv()
        openai_api_key = os.environ.get("OPENAI_API_KEY")
        if not env or not openai_api_key:
            raise ValueError("OPENAI_API_KEY not found in environment variables.")
        async_client = AsyncOpenAI(
            api_key=openai_api_key,
            max_retries=max_retries,
            timeout=OPENAI_REQUEST_TIMEOUT_SECONDS,
        )
        return async_client
    except ValueError as e:
        print(f"Environment configuration error: {e}")
        return None
    except (OSError, IOError) as e:
        print(f"Failed to load environment file: {e}")
        return None


def get_openai_async_client() -> AsyncOpenAI | None:
    global _async_client
    if _async_client is None:
        _async_client = init_llm_openai_async()
    return _async_client


def get_openai_sync_client() -> OpenAI | None:
    global _sync_client
    if _sync_client is None:
        _sync_client = init_llm_openai()
    return _sync_client
