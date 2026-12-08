<!-- Generated: 2026-12-08 | Files scanned: 16 (src/pipeline, src/ingestion, src/transcription, src/embedder) | Token estimate: ~1450 -->

# Pipeline

Offline processing of episodes, RSS feed to searchable vectors. Orchestrator:
`src/pipeline/orchestrator.py` (`run_pipeline`). Stage wrappers:
`src/pipeline/stages.py`.

## Stages

`ProcessingStage` (`src/db/models.py`), stored on `episodes.processing_stage`:

```text
SYNCED ─► AUDIO_DOWNLOADED ─► FORMATTED_TRANSCRIPT ─► EMBEDDED
```

The stage is the last one that succeeded. A failure does not change it: it is
recorded beside it, in `error_stage` (the stage the episode was trying to
reach), `error_message` and `error_at`.

| Stage                  | Wrapper (`stages.py`)       | Work done in                           | Reads                    | Writes                                                        |
| ---------------------- | --------------------------- | -------------------------------------- | ------------------------ | ------------------------------------------------------------- |
| `SYNCED`               | `run_sync_stage`            | `ingestion/sync_episodes.py`, `episode_numbering.py` | RSS feed   | `episodes` rows, feed fields of known episodes, podcast description, image and language |
| `AUDIO_DOWNLOADED`     | `run_download_stage`        | `ingestion/audio_scrap.py`             | `audio_url`              | `data/{podcast}/audio/*.mp3`, bucket `{podcast}/audio/`, `audio_file_path` |
| `FORMATTED_TRANSCRIPT` | `run_transcription_stage`   | `transcription/gemini_transcript.py`   | audio file               | local + bucket transcript, `formatted_transcript_path`; `transcription_model` and `transcribed_at` as soon as a fresh transcript is on disk, before the upload |
| `EMBEDDED`             | `run_embedding_stage`       | `embedder/embed.py`, `chunker/`        | transcript               | `.npy` cache, Qdrant points                                   |

- Gemini does transcription and speaker identification in one call.
- Embedding is three-tier: points already in Qdrant → local `.npy` → fresh
  Voyage call. A transcript stored as a bucket URL is first downloaded to the
  canonical local path (`storage/transcript_paths.resolve_local_transcript`).

## Episode selection (`filter_episode`)

- With `--limit N` (default 5): the N most recently published episodes of the
  podcast that are not `EMBEDDED` and have no recorded failure (`error_at` is null).
- With `--episode-id`: those episode numbers, same exclusion.
- `--force` drops the exclusion and re-runs every stage.
- A recorded failure keeps the episode out of later runs until it is cleared.
  Every writer of `processing_stage` clears it, so a stage that succeeds
  clears it, and so does `scripts/reset_episodes.py`.
- `scripts/reprocess_failed.py` clears the failure and runs download,
  transcription and embedding (never sync) on the episode, which resumes
  after its last completed stage. An episode that failed while already
  `EMBEDDED` is run with `force`, in its own call: every stage is redone,
  a new transcription included. If the run raises, the failures it did not
  reach are recorded again (`error_at` is then the time of the restore). Its
  summary is read back from the database: reprocessed means `EMBEDDED` with
  no failure.

## CLI (`python -m src.pipeline`)

`--podcast` (name or slug, required), `--full`, `--episode-id`, `--limit`,
`--stages` (`sync`, `download`, `format_transcript`, `embed`), `--force`, `--dry-run`, `--verbose`, `--no-cloud`,
`--no-cloud-audio` (keep audio local when the bucket is small).

`run_pipeline` returns the list of failed episodes (dicts with the error);
an empty list is a clean run. Exit codes: 0 clean, 1 the run crashed, 2 at
least one episode failed (the count goes to stderr).

## Failure handling

- Each stage wrapper after sync returns `(succeeded, failed)`; `run_sync_stage`
  returns nothing. Failed episodes leave the
  list; the next stage only sees the survivors.
- A failed download, transcription or embedding is recorded on the episode
  (`record_episode_error`); its stage stays where it was. When the failure
  itself cannot be recorded (database down), it is logged and the stage goes
  on with the other episodes.
- A transcription counts as done only once its stage is written: a failed
  upload or stage write keeps the episode out of embedding.
- A transient provider error is retried inside the provider SDK with
  backoff, up to `PROVIDER_MAX_ATTEMPTS` attempts per call (default 5, range
  1 to 10, `src/retry_config.py`). The CLI checks it before a run, dry or
  real, and `run_pipeline` validates it once at the start and aborts with
  `ValueError` before touching any episode (no failure is recorded). It is a
  number of attempts, not a duration: with 5 attempts the backoff adds up to
  about 30 s (Gemini) or 15 s (Voyage), so a rate limit that lasts a minute
  still fails the call.
  - Gemini: HTTP 408, 429, 500, 502, 503 only; backoff from 2 s, doubling,
    capped at 60 s, with jitter. Request timeout 20 min, also sent to the
    server as its deadline. A 504 (that deadline), a client timeout and a
    network error fail the episode at once. The upload of the audio bytes is
    outside this loop: the SDK resends a chunk at most 3 times and a timeout
    or network error on a chunk fails the upload.
  - Voyage: HTTP 429, 502, 503, 504 and request timeout; not 500. A failed
    connection setup is retried twice by the HTTP adapter, outside the
    budget; a connection error that survives it is not retried. Request
    timeout 120 s.
  - Once the attempts are spent, a Gemini or Voyage failure is recorded on
    the episode and later runs skip it until it is cleared (see Episode
    selection) or `--force` is given. There is no
    retry at stage level: a non-retried error, or an empty Gemini response,
    fails the episode at once.

## Episode numbers

`episode_id` is the position of the episode in its podcast, 1 = oldest,
assigned once by `ingestion/episode_numbering.assign_episode_number` and never
changed: file names, bucket keys and Qdrant payloads are built from it.
