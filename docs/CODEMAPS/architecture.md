<!-- Generated: 2026-12-08 | Files scanned: 55 (src/**/*.py) | Token estimate: ~1450 -->

# Architecture

French-language podcast RAG. Python 3.13 backend (`src/`, 55 files, ~9.3k
lines) plus a Next.js frontend (`ui/`).

## Two runtimes, three stores

```text
                    ┌──────────── offline, run by hand ────────────┐
RSS feed ─► src.pipeline ─► Gemini (transcript) ─► Voyage (embeddings)
                 │ writes
                 ▼
   Postgres (episodes, stages)   S3 bucket (transcripts, audio)   Qdrant (chunks)
                 ▲ reads
                 │
            src.mcp.server  (Fly.io, SSE, JWT)  ◄──  ui/ (Next.js)  or any MCP client
```

- **Pipeline**: writes all three stores. Never deployed; runs on the
  operator's machine. Map: `pipeline.md`.
- **MCP server**: read-only over the same stores. Retrieval and reranking
  only; the answer is written by the client's model.
- **UI**: separate stateless app. Reaches the backend only through the MCP
  server.

## Entry points

| Command                         | File                            | Role                                         |
| ------------------------------- | ------------------------------- | -------------------------------------------- |
| `python -m src.pipeline`        | `src/pipeline/__main__.py`      | Full pipeline CLI (the normal way in)        |
| `python -m src.mcp.server`      | `src/mcp/server.py`             | MCP server, SSE transport, port 9000         |
| `python -m src.query`           | `src/query/__main__.py`         | Interactive chat CLI with conversation memory |
| `python -m src.ingestion`       | `src/ingestion/__main__.py`     | RSS sync alone                               |
| `python -m src.transcription`   | `src/transcription/__main__.py` | Transcription alone                          |
| `python -m src.embedder`        | `src/embedder/__main__.py`      | Embedding alone                              |
| `python -m src.evaluation.generate_dataset` | `src/evaluation/generate_dataset.py` | RAGAS test-set generation       |

## Module map

| Module               | Does                                                              | Depends on                         |
| -------------------- | ----------------------------------------------------------------- | ---------------------------------- |
| `src/model_config.py` | Model names from env vars, one getter per model                  | —                                  |
| `src/retry_config.py` | Attempts per provider call (`PROVIDER_MAX_ATTEMPTS`)             | —                                  |
| `src/logger/`        | `setup_logging`, `log_function` decorator                         | —                                  |
| `src/db/`            | SQLAlchemy models, session, queries; Qdrant client and point ids  | logger                             |
| `src/storage/`       | `BaseStorage`, `LocalStorage`, `CloudStorage` (S3), transcript path resolution | —                     |
| `src/chunker/`       | Token counting (tiktoken), chunking (chonkie), Voyage limit check | —                                  |
| `src/llm/`           | OpenAI clients, speaker-identification prompt                     | retry_config                       |
| `src/ingestion/`     | RSS parse and sync, episode numbering, audio download             | db, logger                         |
| `src/transcription/` | Gemini transcription                                              | db, storage, model_config, retry_config |
| `src/embedder/`      | Voyage embeddings, `.npy` cache, Qdrant upsert                    | db, chunker, transcription, model_config, retry_config |
| `src/pipeline/`      | Stage wrappers and orchestrator                                   | ingestion, transcription, embedder, storage, db, retry_config |
| `src/query/`         | `PodcastQueryService`: Qdrant retrieval, Cohere rerank, temporal sort; `transcript_turns.py`: transcript turn parser, imported by no module yet | model_config (LlamaIndex) |
| `src/mcp/`           | FastMCP server, JWT auth, five tools, podcast lookup              | query, db, storage                 |
| `src/evaluation/`    | RAGAS dataset generation                                          | db, storage, chunker, query        |

Leaves of the import graph (import nothing from `src`): `chunker`, `storage`,
`model_config`, `retry_config`. Start there when adding tests.

## MCP server (`src/mcp/`)

- `config.py` builds everything at import: reads the JWT public key
  (`JWT_PUBLIC_KEY_PATH`), creates the `FastMCP` instance with `JWTVerifier`
  (RS256, issuer `urn:notpatrick:client`, audience `urn:notpatrick:server`),
  then imports the tools. `get_query_service()` builds the query service on
  first use.
- `GET /health` is unauthenticated (Fly and Docker health checks): liveness
  only. `GET /health/ready` (`health.py`), also unauthenticated, probes
  Postgres and Qdrant: 200 or 503, result cached 30 s (5 s for a failure), no
  error text in the answer. Called by the deploy and monitor workflows.
- `observability.py`: `init_sentry()`, called by `server.py` at start; a no-op
  without `SENTRY_DSN`. ERROR log records become Sentry events, except those
  of the readiness probe. The rules for both files are in their module
  docstrings.
- Tools (`src/mcp/tools/`): `list_podcasts`, `ask_podcast`, `list_episodes`,
  `get_episode_info` (returns only `PUBLIC_FIELDS`: no storage path, internal id
  or failure text). Every tool that takes a `podcast`
  resolves it through `podcast_lookup.resolve_podcast`.

## Query path (`ask_podcast`)

```text
question ─► VoyageEmbedding ─► Qdrant top 10 (optional filter: podcast, episode_id)
         ─► Cohere rerank to 5 ─► temporal sort if the question asks for "derniers/récent"
         ─► chunks formatted as Markdown ─► returned to the client
```

Settings: `src/query/config.py` (`similarity_top_k=10`, `rerank_top_n=5`,
dimensions 1024).

## Frontend (`ui/`)

Next.js App Router, Tailwind, shadcn, Biome, Vitest. Stateless: no login, no
database. Podcast list, episode list, episode page (metadata, transcript) and a
player shared by all pages. Reads fixtures or the MCP server
(`PODCAST_DATA_SOURCE`). Vercel deploy is switched off in `deploy.yml`.
Details: `ui/CLAUDE.md`.
