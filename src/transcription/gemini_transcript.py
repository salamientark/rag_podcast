"""Gemini-based audio transcription with speaker identification.

This module provides transcription using Google's Gemini API, which handles
both speech-to-text and speaker identification in a single call.
"""

import logging
import os
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

from src.logger import log_function
from src.model_config import get_transcription_model
from src.retry_config import get_provider_max_attempts

# Seconds before the first retry. The SDK (tenacity wait_exponential_jitter)
# then doubles the delay, caps it at 60s and adds up to 1s of jitter; it does
# not honour Retry-After. A "model overloaded" 503 rarely clears within the
# SDK's default 1s.
GEMINI_RETRY_INITIAL_DELAY = 2.0

# HTTP statuses the client retries: the SDK default list minus 504. A 504 is
# the server giving up at the X-Server-Timeout deadline (see below), so the
# same request would run into the same deadline on every attempt.
GEMINI_RETRY_STATUS_CODES = (408, 429, 500, 502, 503)

# Per-request timeout in milliseconds (the unit of HttpOptions.timeout). The
# SDK hands it to httpx as one value for the connect, read, write and pool
# phases, and sends it as the X-Server-Timeout header, a server-side deadline
# on the whole request. generate_content is not streamed: no byte comes back
# until generation ends, so both limits cap the whole call. Without it httpx
# waits forever and a stalled generate_content hangs the sequential pipeline.
# The resumable upload applies it to each 8 MB chunk, so a large mp3 is not
# capped as a whole.
GEMINI_REQUEST_TIMEOUT_MS = 20 * 60 * 1000

GEMINI_SYSTEM_INSTRUCTION = """You are an expert audio transcriber. Transcribe the following podcast audio.

## Instructions
- **Direct Output Only:** Start your response immediately with the Speakers header. Do not include introductory text like "Here is the transcription" or "Sure, I can do that." No extra at the end either.
- **Speaker Identification:** Identify speakers by name when possible using the episode context provided by the user.
- **Header:** Begin with a bulleted list of speakers detected in the audio (Name: Role/Location).
- **Timestamps:** Include timestamps in [MM:SS] or [HH:MM:SS] format at the start of each speaker turn.
- **Cleaned Verbatim:** Transcribe the spoken words accurately, but remove filler words (e.g., "um", "uh", "like" when used as a filler), stammers, and immediate repetitions/false starts. **Do not** rephrase sentences or change the speaker's vocabulary; simply prune the noise.

## Output Format
**Speakers:**
* **Name:** Role (Location)
* **Name:** Role (Location)

---

[00:00:00] **Speaker Name:** Their dialogue here...

[00:01:23] **Another Speaker:** Their response...
"""


def get_gemini_client() -> genai.Client:
    """Get configured Gemini client.

    The client retries only an APIError with an HTTP status in
    GEMINI_RETRY_STATUS_CODES (408, 429, 500, 502, 503), up to
    PROVIDER_MAX_ATTEMPTS attempts in all (see src.retry_config). Backoff
    starts at GEMINI_RETRY_INITIAL_DELAY, doubles each attempt, is capped at
    60s and gets up to 1s of jitter; Retry-After is not honoured. With the
    default 5 attempts the waits add up to about 30s, so the budget is a
    count, not a duration: a rate limit that lasts a minute still fails.

    Not retried, so the episode fails at once: a 504 (the server deadline set
    by GEMINI_REQUEST_TIMEOUT_MS), a client timeout and a network error
    (connection reset, read timeout).

    These options cover the requests the SDK sends through its retry loop:
    generate_content and the request that opens a file upload. The upload of
    the audio bytes is outside it: the SDK resends an 8 MB chunk at most 3
    times, and only when the response lacks its upload status header; a
    timeout or a network error on a chunk fails the upload at once. Only the
    failed request is repeated: an audio file already uploaded is not sent
    again.

    Returns:
        Configured Gemini client

    Raises:
        ValueError: If GEMINI_API_KEY not found, or PROVIDER_MAX_ATTEMPTS is
            invalid
    """
    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY not found in environment variables")
    retry_options = types.HttpRetryOptions(
        attempts=get_provider_max_attempts(),
        initial_delay=GEMINI_RETRY_INITIAL_DELAY,
        http_status_codes=list(GEMINI_RETRY_STATUS_CODES),
    )
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=GEMINI_REQUEST_TIMEOUT_MS,
            retry_options=retry_options,
        ),
    )


@log_function(logger_name="transcript", log_args=True, log_execution_time=True)
def transcribe_with_gemini(
    file_path: Path,
    description: str,
    model: str | None = None,
) -> dict:
    """Transcribe audio using Gemini with speaker identification.

    Transcribes in the original spoken language (no translation).
    Uses episode description to help identify speakers by name.

    Retries follow get_gemini_client: only an APIError with HTTP 408, 429,
    500, 502 or 503 is retried, and generate_content is repeated without
    uploading the audio again. A 504, a timeout, a network error or an empty
    response fails the episode at once.

    Args:
        file_path: Path to audio file
        description: Episode description for speaker context
        model: Gemini model to use. Defaults to GEMINI_TRANSCRIPTION_MODEL
            (see src.model_config).

    Returns:
        Dict with transcript text, formatted output, and metadata

    Raises:
        FileNotFoundError: If audio file not found
        ValueError: If API key missing
        Exception: If transcription fails, including an empty response
            (no text) and an error left once the retry budget is spent
    """
    logger = logging.getLogger("transcript")
    model = model or get_transcription_model()

    if not file_path.exists():
        raise FileNotFoundError(f"Audio file not found: {file_path}")

    logger.info(f"Starting Gemini transcription of {file_path.name}")
    print(f"Transcribing: {file_path.name}...")
    start_time = time.time()

    client = get_gemini_client()

    try:
        # Upload audio file to Gemini
        logger.info("Uploading audio file to Gemini...")
        audio_file = client.files.upload(file=str(file_path))

        # Build user message with episode context
        user_message = (
            f"## Episode Context\n{description or 'No description available'}"
        )

        # Generate transcription
        logger.info(f"Requesting transcription with model {model}...")
        response = client.models.generate_content(
            model=model,
            contents=[user_message, audio_file],
            config=types.GenerateContentConfig(
                system_instruction=GEMINI_SYSTEM_INSTRUCTION,
            ),
        )

        processing_time = time.time() - start_time

        # Validate response has text content
        if not response.text or not response.text.strip():
            # Log diagnostic info to understand why
            logger.error(f"Gemini returned empty response for {file_path.name}")
            if response.candidates:
                for i, candidate in enumerate(response.candidates):
                    logger.error(
                        f"Candidate {i}: finish_reason={candidate.finish_reason}"
                    )
                    if candidate.safety_ratings:
                        for rating in candidate.safety_ratings:
                            logger.error(
                                f"  Safety: {rating.category}={rating.probability}"
                            )
            else:
                logger.error("No candidates in response")
            raise ValueError(
                f"Gemini returned no text for {file_path.name}. "
                "Check logs for safety ratings or finish reason."
                f"finish_reason={response.candidates[0].finish_reason if response.candidates else 'N/A'}"
            )

        # Extract token usage for logging
        usage_info = {}
        if response.usage_metadata:
            usage = response.usage_metadata
            prompt_tokens = usage.prompt_token_count
            response_tokens = usage.candidates_token_count
            total_tokens = usage.total_token_count
            usage_info = {
                "prompt_tokens": prompt_tokens,
                "response_tokens": response_tokens,
                "total_tokens": total_tokens,
            }
            if prompt_tokens is not None and response_tokens is not None:
                logger.info(
                    f"Token usage - prompt: {prompt_tokens:,}, "
                    f"response: {response_tokens:,}, "
                    f"total: {total_tokens:,}"
                )

        result = {
            "transcript": {
                "text": response.text,
            },
            "formatted_text": response.text,
            "_metadata": {
                "transcriber": "gemini",
                "model": model,
                "processing_time_seconds": processing_time,
                "audio_file": str(file_path),
                **usage_info,
            },
        }

        logger.info(f"Gemini transcription completed in {processing_time:.2f}s")
        print(f"Transcription completed in {processing_time:.1f}s")

        return result

    except Exception as e:
        logger.error(f"Gemini transcription failed: {e}")
        raise Exception(f"Gemini transcription failed: {e}")
    finally:
        client.close()
