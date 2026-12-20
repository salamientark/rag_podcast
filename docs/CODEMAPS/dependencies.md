<!-- Generated: 2026-12-08 | Files scanned: pyproject.toml, .env.example, Dockerfile, fly.toml, docker-compose.yml, .github/workflows/*.yml | Token estimate: ~2000 -->

# Dependencies

## External services

| Service            | Used for                         | Code                                   | Used by           |
| ------------------ | -------------------------------- | -------------------------------------- | ----------------- |
| PostgreSQL         | Episodes, podcasts, stages       | `src/db/database.py`                   | pipeline, MCP     |
| Qdrant             | Chunk vectors                    | `src/db/qdrant_client.py`, `src/query/service.py` | pipeline, MCP |
| S3-compatible bucket | Transcripts, audio             | `src/storage/cloud.py` (boto3)         | pipeline, MCP     |
| Google Gemini      | Transcription + speaker names    | `src/transcription/gemini_transcript.py` | pipeline        |
| OpenAI             | Nothing since summaries were removed (2026-12-08) | `src/llm/openai.py` (client factories, no caller) | none |
| VoyageAI           | Embeddings (documents and queries) | `src/embedder/embed.py`, `src/query/service.py` | pipeline, MCP |
| Cohere             | Reranking                        | `src/query/postprocessors.py`          | MCP               |
| Anthropic          | Answer writing in the chat CLI   | `src/query/__main__.py`                | chat CLI only     |
| Sentry (optional)  | Error reporting                  | `src/mcp/observability.py`             | MCP               |

Local Qdrant: `docker compose up -d` (port 6333, data in `qdrant_storage/`).

## Environment variables (backend)

Template: `.env.example`. Names below are the ones the code reads.

`./sync_env.sh [--dev | --prod]` (default `--dev`) writes `.env` from the
template, with values from Bitwarden. It needs bash 4.4 or newer, `jq`,
`base64` and the `bw` CLI logged in on `vault.bitwarden.eu` (any other server
is refused). Each environment is one secure note, `rag_podcast/dev` or
`rag_podcast/prod`, with one custom field per variable, named like the
variable. A variable with no field keeps its template value; a commented
variable is enabled when a field exists; a field naming no template variable
is ignored and listed. A field with no value writes the variable empty, and a
linked field or one not named like a variable is skipped: both are listed. The
script stops and leaves `.env` as it was when the
item fills no variable or has the same field twice, when a value holds a line
break, a NUL or a single quote, or ends with a backslash, or when `.env` is
not a regular file.
A hand-written `.env` is saved to `.env.bak`; a generated one is replaced
without a backup. `--prod` writes the production values to the local `.env`,
so local tools then act on production: the deployed server still takes its
secrets from Fly.

| Variable                                   | Required by         | Notes                                               |
| ------------------------------------------ | ------------------- | --------------------------------------------------- |
| `BACKEND_URL`                              | everything in `src/db` | Postgres URL. Read at import: `src.db` will not import without it |
| `QDRANT_URL`, `QDRANT_COLLECTION_NAME`     | pipeline, MCP       |                                                     |
| `QDRANT_API_KEY`                           | Qdrant Cloud        | unset for local Qdrant                              |
| `BUCKET_ENDPOINT`, `BUCKET_KEY_ID`, `BUCKET_ACCESS_KEY`, `BUCKET_NAME` | pipeline, MCP |                               |
| `BUCKET_REGION`                            | optional            | signing region, default `ams3`                      |
| `BUCKET_LEGACY_NAMES`                      | optional, pipeline and MCP | former bucket names, comma-separated: stored URLs under them still resolve |
| `GEMINI_API_KEY`                           | pipeline            |                                                     |
| `OPENAI_API_KEY`                           | nothing             | read by `src/llm/openai.py`, which has no caller    |
| `VOYAGE_API_KEY`                           | pipeline, MCP       |                                                     |
| `COHERE_API_KEY`                           | MCP                 | the query service refuses to start without it       |
| `ANTHROPIC_API_KEY`                        | chat CLI, `src/evaluation` |                                                     |
| `JWT_PUBLIC_KEY_PATH`                      | MCP                 | PEM file read at import of `src/mcp/config.py`      |
| `SENTRY_DSN`, `SENTRY_ENVIRONMENT`         | optional, MCP       | error reporting; off when the DSN is unset, environment defaults to `production` |

Model selection, all optional, defaults in `src/model_config.py`:

| Variable                     | Default                  |
| ---------------------------- | ------------------------ |
| `GEMINI_TRANSCRIPTION_MODEL` | `gemini-3-flash-preview` |
| `VOYAGE_EMBEDDING_MODEL`     | `voyage-3.5`             |
| `COHERE_RERANK_MODEL`        | `rerank-v3.5`            |

Changing `VOYAGE_EMBEDDING_MODEL` means re-embedding every episode; the model
must be a key of `VOYAGE_LIMITS` (`src/chunker/token_counter.py`).

Provider retries, optional, default in `src/retry_config.py`:

| Variable                | Default | Meaning                                                                               |
| ----------------------- | ------- | ------------------------------------------------------------------------------------- |
| `PROVIDER_MAX_ATTEMPTS` | `5`     | Attempts per Gemini, Voyage or OpenAI call, first call included; range 1 to 10, `1` disables retries; blank = default, anything else aborts the pipeline CLI (dry run included) and `run_pipeline` at start with a `ValueError`. A count, not a duration. Pipeline only: the MCP server ignores it |

Pipeline client request timeouts (constants, not env): Gemini 20 min
(`GEMINI_REQUEST_TIMEOUT_MS`, `src/transcription/gemini_transcript.py`),
Voyage 120 s (`VOYAGE_REQUEST_TIMEOUT_SECONDS`, `src/embedder/embed.py`),
OpenAI 300 s (`OPENAI_REQUEST_TIMEOUT_SECONDS`, `src/llm/openai.py`).

In `.env.example` but read by no code in `src/`:

- `POSTGRES_PORT`, `POSTGRES_HOST`, `BACKEND_USER_NAME`,
  `BACKEND_USER_PASSWORD`, `BACKEND_DB_NAME`: the parts `.env.example`
  assembles `BACKEND_URL` from; `scripts/init_postgres.sh` reads the port,
  user and database names to create a local database.
- `LANGFUSE_SECRET_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_BASE_URL`: tracing
  for the evaluation script (`scripts/evaluate_ragas/`).
- `DATABASE_URL` (SQLite era) and `FEED_URL` (feeds are now rows of
  `podcasts`): unused.

The UI has its own template, `ui/.env.example`:

| Variable              | Default                            | Read by                     |
| --------------------- | ---------------------------------- | --------------------------- |
| `PODCAST_DATA_SOURCE` | `fixtures`                         | `ui/lib/podcast/data.ts` (`fixtures` or `mcp`) |
| `MCP_SERVER_URL`      | none (required when `mcp`)         | `ui/lib/mcp/client.ts`      |
| `MCP_PRIVATE_KEY`     | none (required when `mcp`)         | `ui/lib/mcp/auth.ts`, base64 PKCS8 PEM |
| `SITE_NAME`           | `Podcasts`                         | `ui/lib/site-config.ts`     |
| `SITE_TAGLINE`        | `Posez vos questions aux podcasts` | `ui/lib/site-config.ts`     |
| `SITE_ACCENT_COLOR`   | `#e11d48`                          | `ui/lib/site-config.ts`, hex only |

`ANSWER_MODEL`, `FOLLOWUP_MODEL` and the provider API keys are listed in the
template for the answer route, which is not built yet.

## Python packages (`pyproject.toml`, managed by `uv`)

- **Data**: `sqlalchemy`, `alembic`, `psycopg2`, `qdrant-client`, `boto3`,
  `uuid-utils`, `numpy`
- **RAG**: `llama-index-core` + Qdrant / Voyage / Cohere / Anthropic / OpenAI
  integrations, `voyageai`, `chonkie`, `tiktoken`
- **Models**: `google-genai`, `openai`
- **Server**: `fastmcp`, `python-jose`
- **Ingestion**: `requests`, `beautifulsoup4`, `lxml`
- **Dev group**: `pytest`, `pytest-cov`, `ragas`, `langchain-*`, `datasets`,
  `pandas`, `rapidfuzz`

## CI and deploy

| Workflow                       | Trigger                         | Does                                                   |
| ------------------------------ | ------------------------------- | ------------------------------------------------------ |
| `.github/workflows/ci.yml`     | push to `main`, PR to `main`    | `ruff check`, `ruff format --check`, `pytest --cov` (unit tests, coverage floor); `ui` job: `pnpm lint`, `typecheck`, `test`, `build` |
| `.github/workflows/deploy.yml` | `CI` succeeded on a push to `main` | `flyctl deploy` of the MCP server, then `GET /health/ready` on the release; Vercel job is off (`if: false`) |
| `.github/workflows/monitor.yml` | twice a day, or by hand        | `GET /health/ready` on production; a failed run is the alert (GitHub email) |

- **Fly.io** (`fly.toml`): app `rag-podcast`, region `cdg`, one shared-CPU
  512 MB machine, stops when idle, health check `GET /health` (liveness). Secrets are set
  with `fly secrets set`; the list is in the `fly.toml` header.
- **Image** (`Dockerfile`): `python:3.13-slim`, `uv sync --frozen --no-dev`,
  copies `src/` only, writes `$PUBLIC_KEY_PEM` to `public_key.pem` at start,
  runs `python -m src.mcp.server --host 0.0.0.0 --port $PORT`.
- **CodeRabbit** (`.coderabbit.yaml`): reviews PRs, assertive profile.
