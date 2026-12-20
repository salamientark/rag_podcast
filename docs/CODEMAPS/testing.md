<!-- Generated: 2026-12-08 | Files scanned: 29 (tests/*.py, no __init__), coverage re-run | Token estimate: ~2000 -->

# Testing

pytest, config in `pyproject.toml`. Rules: root `CLAUDE.md` § "Testing".

## Running

```bash
uv run pytest                  # unit tests only (default filter)
uv run pytest --cov            # + coverage report and the CI floor
uv run pytest -m integration   # real Postgres / Qdrant / bucket
uv run pytest -m live          # paid model APIs
uv run pytest tests/test_chunker.py::test_text_under_the_limit_is_one_chunk
```

## Markers

| Marker        | Meaning                                              | In CI |
| ------------- | ---------------------------------------------------- | ----- |
| (none)        | Unit: hermetic, no network, no database, no API key  | yes   |
| `integration` | Needs a real Postgres, Qdrant or bucket              | no    |
| `live`        | Calls a paid model API                               | no    |
| `slow`        | Long-running; combine with another marker            | —     |

`addopts` carries `-m "not integration and not live"`; a `-m` on the command
line replaces it. `--strict-markers` is on: an undeclared marker is an error.

## Layout

One file per subject in `tests/`, flat.

| File                            | Covers                                                                    |
| ------------------------------- | ------------------------------------------------------------------------- |
| `conftest.py`                   | Placeholder `BACKEND_URL`, throwaway JWT key, `memory_db` fixture         |
| `test_chunker.py`               | `chunker/`: token count, truncation, chunking, Voyage limits              |
| `test_cloud_storage.py`         | `storage/cloud.py`: URLs and keys, S3 client stubbed                      |
| `test_database_queries.py`      | `db/database.py` queries, failure recording and clearing, podcast lookup, pipeline episode selection (`memory_db`) |
| `test_db_helpers.py`            | `validate_database_url`, stage order, constraints, date format            |
| `test_episode_numbering.py`     | `ingestion/episode_numbering.py` + RSS sync numbering (SQLite in memory)  |
| `test_feed_sync.py`             | RSS parsing (dates, duration, guid, channel) and how the sync recognises and refreshes an episode (`memory_db`) |
| `test_ingestion_cli.py`         | `python -m src.ingestion`: the podcast is refreshed from the channel, not under `--dry-run` |
| `test_gemini_client.py`         | Gemini client timeout, retry options and retried statuses (no 504), missing key, transcription uses the factory |
| `test_local_storage.py`         | `storage/local.py` in a temporary directory                               |
| `test_mcp_health.py`            | `/health/ready`: check outcomes, timeout, cache, no error text in the answer, failures logged below ERROR |
| `test_mcp_observability.py`     | `init_sentry`: off without a DSN; with the real SDK, a logged error becomes one event without the question or the error text, a failing readiness check sends none; `scrub_event` |
| `test_mcp_tools.py`             | The four MCP tools, key loading, service singleton, `/health`             |
| `test_model_config.py`          | `model_config.py`: env override and defaults                              |
| `test_naming.py`                | File names and slugs built from titles                                    |
| `test_pipeline_orchestrator.py` | Stage selection and order in `run_pipeline`, stages stubbed; a bad `PROVIDER_MAX_ATTEMPTS` aborts before any episode update; the CLI pre-check used before `--dry-run` |
| `test_pipeline_cli.py`          | `python -m src.pipeline`: dry-run total, exit codes 0, 1 and 2          |
| `test_reprocess_failed.py`      | `scripts/reprocess_failed.py`: forced re-run of embedded failures, errors restored after a crash, results read back, dry run writes nothing |
| `test_podcast_lookup.py`        | `mcp/podcast_lookup.py`, database read stubbed                            |
| `test_point_ids.py`             | Deterministic Qdrant point ids                                            |
| `test_postprocessors.py`        | Temporal sort of retrieved chunks                                         |
| `test_provider_clients.py`      | Voyage and OpenAI client timeout and retry wiring, missing key returns `None`, cached OpenAI clients |
| `test_query_service.py`         | `query/service.py` end to end on an in-memory Qdrant                      |
| `test_retry_config.py`          | `retry_config.py`: default, blank, invalid, range; a bad value stops every client factory; SDK attempt semantics at 1 and N attempts, Gemini 504 not retried |
| `test_schema_baseline.py`       | Baseline migration compared with the models (Alembic diff on SQLite, Postgres DDL offline), refusal of a database holding the old tables; constraints, UTC dates, stored stage values |
| `test_sync_env.py`              | `sync_env.sh` run in a temporary directory against a fake `bw` on `PATH`: options, substitution, quoting, backup, failures; skipped without `bash`, `jq` or `base64` |
| `test_stage_failures.py`        | What download, transcription and embedding write on success and on failure, stores stubbed; every stage writer clears a recorded failure |
| `test_transcript_paths.py`      | Local path vs bucket URL resolution                                       |
| `test_transcript_turns.py`      | `query/transcript_turns.py`: transcript parsing into turns, chunk splitting, fragment location |

## Patterns in use

- **Database**: the `memory_db` fixture (`conftest.py`) swaps
  `src.db.database.SessionLocal` for an in-memory SQLite factory. Every module
  goes through `get_db_session`, so the real query code runs unchanged. Fill it
  with `with memory_db() as session: ...`. Good for queries and constraints;
  not for Postgres-only behaviour.
- **Qdrant + retrieval**: `AsyncQdrantClient(location=":memory:")`, points with
  the production payload, `MockEmbedding`, then
  `PodcastQueryService(config, index=..., reranker=...)`. Filters run for real.
- **MCP tools**: `@mcp.tool()` returns a FastMCP tool object; call the function
  through `.fn`. Get the tool's module with
  `import_module("src.mcp.tools.<name>")` (the package re-exports the tool
  under the same name) and stub what that module imported.
- **Stub at the seam, not the library**: replace the module-level function the
  code under test calls (`monkeypatch.setattr(orchestrator, "run_embedding_stage", ...)`).
- **Async**: `asyncio.run(...)` inside a plain test; no async plugin installed.
- **Files**: `tmp_path`, plus `monkeypatch.chdir(tmp_path)` when the code
  writes under a relative `data/`.
- **Env vars**: `monkeypatch.setenv` / `delenv`; never rely on the developer's
  `.env`. Note that `src.db` and `src.mcp.config` call `load_dotenv()` at
  import, so variables from a local `.env` are present in the test process:
  a test that depends on a variable being absent must remove it or pass the
  value explicitly (see `_config()` in `test_query_service.py`).
- `tiktoken` downloads its encoding on first use and caches it: the chunker
  tests need the network once per machine.

## Coverage (2026-12-08: 70% of `src/`, 438 tests)

Floor: `fail_under = 64` in `pyproject.toml`. `__main__.py` CLIs are excluded
from the measure.

| State         | Modules                                                                                   |
| ------------- | ----------------------------------------------------------------------------------------- |
| ≥ 80%         | `chunker/`, `model_config`, `db/point_ids`, `db/models`, `ingestion/episode_numbering`, `storage/local`, `storage/transcript_paths`, `pipeline/orchestrator`, `query/config`, `query/transcript_turns`, `llm/openai`, `transcription/gemini_transcript`, `retry_config`, `mcp/config`, `mcp/podcast_lookup`, `mcp/tools/*`, `ingestion/sync_episodes` (99%) |
| Partial       | `query/service` (80%), `storage/base` (79%), `db/database` (74%), `storage/cloud` (71%), `pipeline/stages` (71%), `query/postprocessors` (36%) |
| Barely or not | `ingestion/audio_scrap` (18%), `db/qdrant_client` (22%), `embedder/embed` (25%), `evaluation/` (0%), `mcp/server` (0%) |

## What is left, and how to reach it

756 of 2,500 statements uncovered; 80% needs about 260 more. In order of gain:

- **`pipeline/stages` (76)**: each wrapper mixes provider call, file write and
  database update. Stub `get_cloud_storage`, the provider function and use
  `memory_db`; a split into one file per stage would make this simpler and is
  due anyway (size rule).
- **`embedder/embed` (145)**: stub `embed_text` (Voyage) and the Qdrant
  helpers, or run them against an in-memory `QdrantClient`; `tmp_path` for the
  `.npy` cache. The three-tier cache logic is the part worth testing.
- **`ingestion/audio_scrap` (164)**: stub `requests`; `memory_db` + `tmp_path`.
- **`db/qdrant_client` (113)**: `get_qdrant_client` builds a client from env;
  point it at `QdrantClient(location=":memory:")`.
- **`evaluation/` (107)**: operator tooling, depends on dev-only packages.
  Candidate for `omit` rather than tests.
