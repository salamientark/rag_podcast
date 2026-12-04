# LLM Module

## Purpose

This module provides LLM integration for the RAG podcast system. Currently focused on speaker identification from podcast transcripts using OpenAI's API.

## Key Files

### `openai.py`

- **`init_llm_openai()`** - Factory function that initializes the OpenAI client
  - Loads environment variables via dotenv
  - Returns `OpenAI` client or `None` on failure
  - Handles missing API keys gracefully

### `prompts.py`

- **`_speaker_identification_prompt()`** - Returns the system prompt for speaker identification
  - Identifies real speaker names from generic labels (Speaker A, B, etc.)
  - Assumes host is named "Patrick" and has the most dialogue
  - Expects JSON output: `{"Speaker A": "Name1", "Speaker B": "Name2"}`
  - Falls back to "Unknown" for unidentifiable speakers

## Important Patterns

### Initialization Pattern

```python
client = init_llm_openai()  # None on missing key or client build failure; ValueError on invalid PROVIDER_MAX_ATTEMPTS
if client:
    # Use client
else:
    # Handle gracefully
```

### Environment Configuration

Requires `OPENAI_API_KEY` in environment variables. Uses `dotenv` to load from `.env` file.

## Gotchas

1. **Silent Failures**: `init_llm_openai()` prints errors but returns `None` (missing key, client build failure). Always check for `None` before use. An invalid `PROVIDER_MAX_ATTEMPTS` is the exception: it raises `ValueError` (same for `init_llm_openai_async()`).

2. **Hardcoded Host Name**: Speaker identification prompt assumes host is named "Patrick". Modify for different podcasts.

3. **Retries live in the SDK**: both clients are built with `max_retries` from `src/retry_config.py` (`PROVIDER_MAX_ATTEMPTS` minus one). The SDK retries connection errors, timeouts, 408, 409, 429 and 5xx, and honours `retry-after` up to 60 s. Request timeout is 300 s (`OPENAI_REQUEST_TIMEOUT_SECONDS`), with 5 s to connect (`OPENAI_CONNECT_TIMEOUT_SECONDS`). A retry carries no idempotency key: a timeout after the server finished can bill a second generation. Do not wrap calls in another retry loop.

4. **Missing Base Classes**: README references non-existent `base.py` and `LLMProvider` abstract class.

5. **No Model Configuration**: Model must be specified at call time.

6. **Environment Loading**: `load_dotenv()` called every time `init_llm_openai()` is invoked.

## Usage Example

```python
from src.llm import init_llm_openai, _speaker_identification_prompt

client = init_llm_openai()
if not client:
    print("Failed to initialize LLM")
    return

prompt = _speaker_identification_prompt()
response = client.responses.create(
    model="gpt-5",
    instructions=prompt,
    input=transcript_text,
)
result = response.output_text
```
