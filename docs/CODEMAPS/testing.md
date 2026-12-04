<!-- Generated: 2026-12-03 | Files scanned: 20 (tests/*.py, no __init__), coverage not re-run | Token estimate: ~950 -->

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
| `test_database_queries.py`      | `db/database.py` queries, podcast lookup, pipeline episode selection (`memory_db`) |
| `test_db_helpers.py`            | `validate_database_url`, stage order, constraints, date format            |
| `test_episode_numbering.py`     | `ingestion/episode_numbering.py` + RSS sync numbering (SQLite in memory)  |
| `test_gemini_client.py`         | Gemini client timeout, retry options and retried statuses (no 504), missing key, transcription uses the factory |
| `test_local_storage.py`         | `storage/local.py` in a temporary directory                               |
| `test_mcp_health.py`            | `/health/ready`: check outcomes, timeout, cache, no error text in the answer |
| `test_mcp_observability.py`     | `init_sentry`: off without a DSN; with the real SDK, a logged error becomes one event without the question or the error text; `scrub_event` |
| `test_mcp_tools.py`             | The five MCP tools, key loading, service singleton, `/health`             |
| `test_model_config.py`          | `model_config.py`: env override and defaults                              |
| `test_naming.py`                | File names and slugs built from titles                                    |
| `test_pipeline_orchestrator.py` | Stage selection and order in `run_pipeline`, stages stubbed; a bad `PROVIDER_MAX_ATTEMPTS` aborts before any episode update; the CLI pre-check used before `--dry-run` |
| `test_podcast_lookup.py`        | `mcp/podcast_lookup.py`, database read stubbed                            |
| `test_point_ids.py`             | Deterministic Qdrant point ids                                            |
| `test_postprocessors.py`        | Temporal sort of retrieved chunks                                         |
| `test_provider_clients.py`      | Voyage and OpenAI client timeout and retry wiring, missing key returns `None`, cached OpenAI clients |
| `test_query_service.py`         | `query/service.py` end to end on an in-memory Qdrant                      |
| `test_retry_config.py`          | `retry_config.py`: default, blank, invalid, range; a bad value stops every client factory; SDK attempt semantics at 1 and N attempts, Gemini 504 not retried |
| `test_summary_stage.py`         | Summarization stage: transcript read through the resolver, stores stubbed |
| `test_transcript_paths.py`      | Local path vs bucket URL resolution                                       |

`test_elevenlabs_preprocess.py` (untracked) skips itself: its module is not in
the tree.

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

## Coverage (2026-12-01: 51% of `src/`, 220 tests)

Floor: `fail_under = 48` in `pyproject.toml`. `__main__.py` CLIs are excluded
from the measure.

| State         | Modules                                                                                   |
| ------------- | ----------------------------------------------------------------------------------------- |
| ≥ 80%         | `chunker/`, `model_config`, `db/point_ids`, `db/models`, `ingestion/episode_numbering`, `storage/local`, `storage/transcript_paths`, `pipeline/orchestrator`, `query/service`, `query/config`, `mcp/config`, `mcp/podcast_lookup`, `mcp/tools/*` |
| Partial       | `db/database` (70%), `storage/cloud` (69%), `ingestion/sync_episodes` (43%), `query/postprocessors` (36%) |
| Barely or not | `pipeline/stages` (10%), `embedder/embed` (16%), `ingestion/audio_scrap` (18%), `db/qdrant_client` (22%), `transcription/` (22–31%), `llm/openai` (22%), `evaluation/` (0%), `mcp/server` (0%) |

## What is left, and how to reach it

1,145 statements uncovered; 80% needs about 680 more. In order of gain:

- **`pipeline/stages` (238)**: each wrapper mixes provider call, file write and
  database update. Stub `get_cloud_storage`, the provider function and use
  `memory_db`; a split into one file per stage would make this simpler and is
  due anyway (size rule).
- **`embedder/embed` (159)**: stub `embed_text` (Voyage) and the Qdrant
  helpers, or run them against an in-memory `QdrantClient`; `tmp_path` for the
  `.npy` cache. The three-tier cache logic is the part worth testing.
- **`ingestion/audio_scrap` (164)**: stub `requests`; `memory_db` + `tmp_path`.
- **`db/qdrant_client` (113)**: `get_qdrant_client` builds a client from env;
  point it at `QdrantClient(location=":memory:")`.
- **`ingestion/sync_episodes` (70)**: RSS parsing, from a small feed fixture.
- **`transcription/` (71)**, **`llm/openai` (32)**: thin provider wrappers.
  Stub the client; low value per test.
- **`evaluation/` (107)**: operator tooling, depends on dev-only packages.
  Candidate for `omit` rather than tests.
