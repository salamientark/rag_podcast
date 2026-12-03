"""Retry budget for calls to the model providers (Gemini, Voyage, OpenAI).

Each provider SDK ships its own retry loop with exponential backoff. By
default Gemini and Voyage never retry, and OpenAI retries twice. This module
holds the one number the three clients share, so a transient error no longer
fails an episode on the first try.

What each SDK retries (checked in google-genai 1.59.0, voyageai 0.3.7 and openai
2.8.1):

- Gemini: HTTP 408, 429, 500, 502, 503 and 504 only. Network errors and
  client-side timeouts are not retried.
- Voyage: HTTP 429, 502, 503, 504 and request timeouts. Not HTTP 500, not
  connection errors.
- OpenAI: connection errors, timeouts, HTTP 408, 409, 429 and 5xx.

| Variable              | Meaning                                                  |
|-----------------------|----------------------------------------------------------|
| PROVIDER_MAX_ATTEMPTS | Attempts per provider call, first call included (1..10)  |

The getter reads the variable at call time, like `src.model_config`.
"""

import os

from dotenv import load_dotenv

PROVIDER_MAX_ATTEMPTS_ENV = "PROVIDER_MAX_ATTEMPTS"
DEFAULT_PROVIDER_MAX_ATTEMPTS = 5
MIN_PROVIDER_MAX_ATTEMPTS = 1
MAX_PROVIDER_MAX_ATTEMPTS = 10


def get_provider_max_attempts() -> int:
    """Get how many times a provider call is attempted before it fails.

    The count includes the first call: 1 means no retry.

    Returns:
        The value of PROVIDER_MAX_ATTEMPTS, or the default when it is unset
        or blank.

    Raises:
        ValueError: If PROVIDER_MAX_ATTEMPTS is not an integer between
            MIN_PROVIDER_MAX_ATTEMPTS and MAX_PROVIDER_MAX_ATTEMPTS.
    """
    load_dotenv()
    raw = os.getenv(PROVIDER_MAX_ATTEMPTS_ENV, "").strip()
    if not raw:
        return DEFAULT_PROVIDER_MAX_ATTEMPTS

    try:
        attempts = int(raw)
    except ValueError:
        attempts = None
    if attempts is None or not (
        MIN_PROVIDER_MAX_ATTEMPTS <= attempts <= MAX_PROVIDER_MAX_ATTEMPTS
    ):
        raise ValueError(
            f"{PROVIDER_MAX_ATTEMPTS_ENV} must be an integer between "
            f"{MIN_PROVIDER_MAX_ATTEMPTS} and {MAX_PROVIDER_MAX_ATTEMPTS}, "
            f"got {raw!r}"
        )
    return attempts
