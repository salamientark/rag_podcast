# RAG Podcast - Source Code Documentation

## Project Overview

This is a French-language podcast RAG (Retrieval Augmented Generation) system for notpatrick's podcasts. It provides end-to-end processing from RSS feed ingestion to semantic search via an MCP server.

For orientation (where things are, how they connect), read the codemaps in
`docs/CODEMAPS/` first. This file carries the contracts.

This documentation is intended to be a **source of truth for automated code reviews** (e.g., CodeRabbit) and for humans. When in doubt, prefer the **Contracts / Invariants** section below.

## Architecture

```
src/
├── chunker/       # Token counting and text chunking
├── db/            # PostgreSQL + Qdrant database layer
├── embedder/      # VoyageAI embedding generation
├── evaluation/    # RAGAS evaluation dataset generation
├── ingestion/     # RSS sync, audio download, reconciliation
├── llm/           # OpenAI integration
├── logger/        # Centralized logging utilities
├── mcp/           # MCP server for Claude Desktop integration
├── pipeline/      # Processing orchestrator
├── query/         # RAG query engine with French support
├── storage/       # Local/cloud storage abstraction
└── transcription/ # Gemini transcription with speaker identification
```

## Processing Pipeline (High Level)

Episodes flow through these stages tracked in the database:

1. **SYNCED** → `ingestion/sync_episodes.py` - RSS metadata to database
2. **AUDIO_DOWNLOADED** → `ingestion/audio_scrap.py` - Download audio files
3. **FORMATTED_TRANSCRIPT** → `transcription/gemini_transcript.py` - Gemini transcription + speaker identification
4. **EMBEDDED** → `embedder/embed.py` - VoyageAI embeddings to Qdrant

Note: `RAW_TRANSCRIPT` stage exists in the enum for backward compatibility but is skipped in the current pipeline.

Run the full pipeline:

```bash
uv run -m src.pipeline --podcast "Le rendez-vous Tech" --limit 5
```

---

## Contracts / Invariants (Review-Grade)

These are the rules that other modules rely on. Code reviews should treat violations as bugs.

### Identity & Keys (SQL + Qdrant)

- **`Episode.uuid` is the SQL primary key** (string UUID7). It is the only globally unique identifier.
- **`Episode.episode_id` is NOT globally unique**. It is a sequential integer **within a podcast**.
- Any cross-podcast lookup must use `uuid` (or `(podcast, episode_id)` if explicitly scoped).
- Qdrant points must be linkable back to SQL via payload field:
  - **`db_uuid`** (string) == `Episode.uuid`

### ProcessingStage monotonicity

- Stages are ordered: `SYNCED → AUDIO_DOWNLOADED → RAW_TRANSCRIPT → FORMATTED_TRANSCRIPT → EMBEDDED`.
- Normal pipeline execution must only move stages **forward**.
- The only allowed downgrade is during **reconciliation** when an episode is marked `EMBEDDED` but is not found in Qdrant.

### Filesystem layout (canonical)

Local filesystem layout is expected to be consistent across modules:

- Audio:
  - `data/{podcast}/audio/episode_{episode_id:03d}_*.mp3` (pipeline)
  - Some legacy scripts also use `data/audio/episode_{episode_id:03d}_*.mp3` (ingestion)
- Transcripts:
  - `data/{podcast}/transcripts/episode_{episode_id:03d}/formatted_episode_{episode_id:03d}.txt`
- Embeddings (local cache):
  - `data/{podcast}/embeddings/episode_{episode_id:03d}_d{dimensions}.npy`
  - File may contain 1D (legacy single chunk) or 2D (multi-chunk) arrays.

If a module introduces a new path convention, it must update:

- pipeline stage wrappers
- reconciliation logic
- documentation (this file + module CLAUDE.md)

### Qdrant payload contract (required fields)

Every Qdrant point inserted for an episode must include at least:

- `db_uuid` (string) — required for episode-level filtering
- `podcast` (string)
- `episode_id` (int) — per-podcast id, used for display and some filters
- `title` (string)
- `dimensions` (int)
- `publication_date` (ISO 8601 string)
- `chunk_index` (int, default 0)
- `total_chunks` (int, default 1)
- `text` (string) — required for RAG responses

### Qdrant indexes (required)

Before filtering/scrolling by payload fields, the collection must have payload indexes:

- `episode_id`: INTEGER
- `db_uuid`: KEYWORD

The helper `ensure_payload_indexes()` exists for this purpose.

---

## Review Guidelines (for CodeRabbit / humans)

When reviewing changes:

1. **Do not introduce new DB lookups by `Episode.id`**. The model does not have an `id` column; use `uuid` or `(podcast, episode_id)`.
2. **Any Qdrant filter must ensure payload indexes exist** (or call helper).
3. **Avoid global side effects** in import time (e.g., `load_dotenv()` inside dataclass body, global `Settings.*` in LlamaIndex) unless explicitly justified.
4. **Storage abstraction**: new file writes should go through `BaseStorage` where possible; do not hardcode cloud URLs/paths in business logic.
5. **Stage transitions** must respect monotonicity rules.

---

## Known Broken / Tech Debt (current code reality)

These are not "gotchas"; they are known runtime issues or inconsistencies that should be fixed.

1. **Import-time side effects**: `src/db/database.py` reads `BACKEND_URL` and builds the engine at import; `src/mcp/config.py` reads the JWT public key file at import; `src/query/config.py` calls `load_dotenv()` at import. Tests work around the first two in `tests/conftest.py` (placeholder URL, throwaway key); see `docs/CODEMAPS/testing.md`.
2. **Global Settings conflicts**: query modules set `llama_index.core.Settings.*` globally; multiple instances can conflict.
3. **Partial retry coverage**: the pipeline clients (Gemini, Voyage, OpenAI) retry transient errors through `src/retry_config.py` and now set a request timeout (Gemini 20 min, Voyage 120 s, OpenAI 300 s). Still debt: Gemini does not retry a 504 (the server deadline, left out on purpose), a client timeout or a network error, and its audio upload has a fixed SDK loop outside the budget; Voyage does not retry HTTP 500, and a connection error only through the HTTP adapter (twice, no backoff, outside the budget); the budget is a count, not a duration, so a rate limit that outlasts the backoff (about 30 s Gemini, 15 s Voyage) still fails the episode; and the LlamaIndex Voyage embedder and Cohere reranker used by the MCP server keep library defaults. An episode whose attempts are spent is still marked `ERROR` on transcription or embedding.
4. **`get_cloud_storage()` is not cached**, whatever its docstring says: every call builds a new boto3 client.

Model names: every module reads them from `src/model_config.py`. Do not hardcode a model name elsewhere.

---

## Core Technologies

| Component     | Technology                                       |
| ------------- | ------------------------------------------------ |
| Transcription | Google Gemini (gemini-3-flash-preview)           |
| Embeddings    | VoyageAI (`voyage-3.5`, env-overridable)         |
| Vector Store  | Qdrant                                           |
| SQL Database  | PostgreSQL with SQLAlchemy (Alembic migrations)  |
| LLM           | Claude (chat CLI) + OpenAI (summaries)           |
| Reranking     | Cohere (`rerank-v3.5`, env-overridable)          |
| Framework     | LlamaIndex                                       |

## Environment Variables

```bash
# Database
BACKEND_URL=postgresql://user:password@host:5432/dbname
QDRANT_URL=http://localhost:6333
QDRANT_COLLECTION_NAME=podcast_episodes
QDRANT_API_KEY=xxx  # Optional for local

# API Keys
ANTHROPIC_API_KEY=xxx
VOYAGE_API_KEY=xxx
OPENAI_API_KEY=xxx
GEMINI_API_KEY=xxx
COHERE_API_KEY=xxx

# MCP server auth
JWT_PUBLIC_KEY_PATH=./public_key.pem

# Cloud Storage (any S3-compatible provider)
BUCKET_ENDPOINT=https://...
BUCKET_KEY_ID=xxx
BUCKET_ACCESS_KEY=xxx
BUCKET_NAME=xxx
BUCKET_REGION=ams3  # Optional
BUCKET_LEGACY_NAMES=old-name  # Optional: former bucket names, comma-separated

# Model selection (optional, defaults in src/model_config.py)
GEMINI_TRANSCRIPTION_MODEL=gemini-3-flash-preview
OPENAI_SUMMARY_MODEL=gpt-5.2
VOYAGE_EMBEDDING_MODEL=voyage-3.5   # changing it requires re-embedding everything
COHERE_RERANK_MODEL=rerank-v3.5

# Provider retries (optional, default in src/retry_config.py)
PROVIDER_MAX_ATTEMPTS=5   # attempts per Gemini / Voyage / OpenAI call, first included; 1-10, blank = 5, else the pipeline CLI and run_pipeline abort at start (standalone src.transcription / src.embedder fail at the first provider call); pipeline only
```

The full table, with which runtime needs which variable:
`docs/CODEMAPS/dependencies.md`.

## Code Quality

```bash
uv run ruff format
uv run ruff check
uv run pytest --cov
```

Test rules: root `CLAUDE.md` § "Testing". Test layout: `docs/CODEMAPS/testing.md`.

## Module Documentation

Each module has its own `CLAUDE.md` with detailed documentation:

- [chunker/CLAUDE.md](chunker/CLAUDE.md) - Token counting, text chunking
- [db/CLAUDE.md](db/CLAUDE.md) - PostgreSQL + Qdrant dual-database
- [embedder/CLAUDE.md](embedder/CLAUDE.md) - VoyageAI embedding generation
- [ingestion/CLAUDE.md](ingestion/CLAUDE.md) - RSS sync, audio download
- [llm/CLAUDE.md](llm/CLAUDE.md) - OpenAI speaker identification
- [logger/CLAUDE.md](logger/CLAUDE.md) - Centralized logging
- [mcp/CLAUDE.md](mcp/CLAUDE.md) - MCP server for Claude Desktop integration
- [pipeline/CLAUDE.md](pipeline/CLAUDE.md) - 5-stage orchestrator
- [query/CLAUDE.md](query/CLAUDE.md) - RAG query engine
- [storage/CLAUDE.md](storage/CLAUDE.md) - Local/cloud abstraction
- [transcription/CLAUDE.md](transcription/CLAUDE.md) - Gemini transcription
