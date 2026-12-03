"""Retry budget for calls to the model providers (Gemini, Voyage, OpenAI).

Each provider SDK ships its own retry loop with exponential backoff. By
default Gemini and Voyage never retry, and OpenAI retries twice. This module
holds the one number the three clients share, so a transient error no longer
fails an episode on the first try.

What each SDK retries (checked in google-genai 1.59.0, voyageai 0.3.7 and openai
2.8.1):

- Gemini: HTTP 408, 429, 500, 502 and 503 only. The SDK would also retry
  504; `src.transcription.gemini_transcript` leaves it out, because a 504 is
  the server deadline and the retry would hit it again. Network errors and
  client-side timeouts are not retried, and the upload of the audio bytes has
  its own fixed loop that ignores this budget.
- Voyage: HTTP 429, 502, 503, 504 and request timeouts. Not HTTP 500. A
  failed connection setup is retried twice by the requests adapter, outside
  this budget; a connection error that survives it is not retried.
- OpenAI: connection errors, timeouts, HTTP 408, 409, 429 and 5xx.

The budget is a number of attempts, not a duration. With the default 5 the
backoff adds up to about 30 s for Gemini, 15 s for Voyage and 8 s for OpenAI:
a rate limit that lasts longer still fails the call.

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
