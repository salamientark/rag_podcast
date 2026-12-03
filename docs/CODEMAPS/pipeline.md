<!-- Generated: 2026-12-03 | Files scanned: 16 (src/pipeline, src/ingestion, src/transcription, src/embedder) | Token estimate: ~1000 -->

# Pipeline

Offline processing of episodes, RSS feed to searchable vectors. Orchestrator:
`src/pipeline/orchestrator.py` (`run_pipeline`). Stage wrappers:
`src/pipeline/stages.py`. Contracts: `src/pipeline/CLAUDE.md`.

## Stages

`ProcessingStage` (`src/db/models.py`), stored on `episodes.processing_stage`:

```text
SYNCED ─► AUDIO_DOWNLOADED ─► (RAW_TRANSCRIPT) ─► FORMATTED_TRANSCRIPT ─► EMBEDDED
                                   skipped                                   │
ERROR  ◄── set when transcription or embedding fails for an episode ─────────┘
```

| Stage                  | Wrapper (`stages.py`)       | Work done in                           | Reads                    | Writes                                                        |
| ---------------------- | --------------------------- | -------------------------------------- | ------------------------ | ------------------------------------------------------------- |
| `SYNCED`               | `run_sync_stage`            | `ingestion/sync_episodes.py`, `episode_numbering.py` | RSS feed   | `episodes` rows                                               |
| `AUDIO_DOWNLOADED`     | `run_download_stage`        | `ingestion/audio_scrap.py`             | `audio_url`              | `data/{podcast}/audio/*.mp3`, bucket `{podcast}/audio/`, `audio_file_path` |
| `FORMATTED_TRANSCRIPT` | `run_transcription_stage`   | `transcription/gemini_transcript.py`   | audio file               | local + bucket transcript, `formatted_transcript_path`        |
| (no stage change)      | `run_summarization_stage`   | `transcription/summarize.py`           | transcript               | bucket `{podcast}/summaries/`, `summary_path`                 |
| `EMBEDDED`             | `run_embedding_stage`       | `embedder/embed.py`, `chunker/`        | transcript               | `.npy` cache, Qdrant points                                   |

- `RAW_TRANSCRIPT` stays in the enum for old rows. Gemini does transcription
  and speaker identification in one call; nothing sets this stage any more.
- Summarisation always runs right after transcription, inside the same
  `if` block of `run_pipeline`. It needs the bucket even with `--no-cloud`.
- Embedding is three-tier: points already in Qdrant → local `.npy` → fresh
  Voyage call. A transcript stored as a bucket URL is first downloaded to the
  canonical local path (`storage/transcript_paths.resolve_local_transcript`).

## Episode selection (`filter_episode`)

- With `--limit N` (default 5): the N most recently published episodes of the
  podcast that are neither `EMBEDDED` nor `ERROR`.
- With `--episode-id`: those episode numbers, same exclusion.
- `--force` drops the exclusion and re-runs every stage.
- `ERROR` is terminal: the episode is skipped until reset by hand
  (`scripts/reset_episodes.py`, `scripts/reprocess_failed.py`).

## CLI (`python -m src.pipeline`)

`--podcast` (name or slug, required), `--full`, `--episode-id`, `--limit`,
`--stages` (`sync`, `download`, `raw_transcript`, `format_transcript`,
`embed`), `--force`, `--dry-run`, `--verbose`, `--no-cloud`,
`--no-cloud-audio` (keep audio local when the bucket is small).

`run_pipeline` returns the list of failed episodes (dicts with the error);
an empty list is a clean run.

## Failure handling

- Each stage wrapper returns `(succeeded, failed)`. Failed episodes leave the
  list; the next stage only sees the survivors.
- A failed transcription or embedding sets `ERROR` on the episode. A failed
  download or summary does not change the stage.
- A transient provider error is retried inside the provider SDK with
  backoff, up to `PROVIDER_MAX_ATTEMPTS` attempts per call (default 5, range
  1 to 10, `src/retry_config.py`). `run_pipeline` validates it once at the
  start and aborts with `ValueError` before touching any episode (no `ERROR`).
  - Gemini: HTTP 408, 429, 500, 502, 503, 504 only; backoff from 2 s,
    doubling, capped at 60 s, with jitter. Timeouts and network errors fail
    the episode at once. Request timeout 20 min.
  - Voyage: HTTP 429, 502, 503, 504 and request timeout; not 500, not
    connection errors. Request timeout 120 s.
  - OpenAI: connection errors, timeouts, 408, 409, 429, 5xx; honours
    `retry-after`. Request timeout 300 s. A retry carries no idempotency key,
    so a timeout after the server finished can bill a second generation.
  - The episode fails for that run only once the attempts are spent: it gets
    `ERROR`, and later runs skip it unless `--force`. There is no retry at
    stage level: a non-retried error, or an empty Gemini response, fails the
    episode at once.

## Episode numbers

`episode_id` is the position of the episode in its podcast, 1 = oldest,
assigned once by `ingestion/episode_numbering.assign_episode_number` and never
changed: file names, bucket keys and Qdrant payloads are built from it.
