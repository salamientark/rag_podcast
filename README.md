# rag_podcast

Turns podcast episodes into searchable, citable transcripts and serves them to
readers and to language-model clients.

- An **offline pipeline** reads a podcast's RSS feed, downloads the audio,
  transcribes it and indexes it for search. It runs by hand on
  the operator's machine.
- An **MCP server** gives read-only access to the result: search over
  transcripts, episode lists. It is the only deployed backend.
- A **Next.js frontend** (`ui/`) shows episode pages with a player. It talks to
  the MCP server and has no database of its own.

The backend is being reworked. For the current layout, entry points, stores and
external services, read the maps in [`docs/CODEMAPS/`](docs/CODEMAPS/).

## Requirements

- Python 3.13 and [uv](https://docs.astral.sh/uv/)
- Node.js and pnpm, for the frontend
- A PostgreSQL database, a vector store and an S3-compatible bucket
- API keys for the model providers

The full list of environment variables, and which runtime needs which, is in
[`docs/CODEMAPS/dependencies.md`](docs/CODEMAPS/dependencies.md).

## Setup

```bash
uv sync
cp .env.example .env          # then fill it in, or: ./sync_env.sh (values from Bitwarden)
uv run alembic upgrade head   # migrate the database BACKEND_URL points to
git config core.hooksPath .githooks
```

## Run

```bash
uv run -m src.pipeline --podcast "<name or slug>" --limit 1 --dry-run
uv run -m src.mcp.server      # MCP server on 127.0.0.1:9000
cd ui && pnpm install && pnpm dev
```

## Test

```bash
uv run pytest                 # unit tests: no network, no database
uv run ruff check . && uv run ruff format --check .
cd ui && pnpm biome check .
```

## Documentation

| Where                 | What                                              |
| --------------------- | ------------------------------------------------- |
| `CLAUDE.md`           | Rules for any change in this repo                 |
| `CONTEXT.md`          | Vocabulary                                        |
| `docs/CODEMAPS/`      | Where things are and how they connect             |
| `docs/adr/`           | Decisions that are hard to reverse, and why       |
| `docs/specs/`         | What is being built                               |
| `docs/reports/`       | What spikes, evaluations and reviews found        |
| `docs/brainstorm/`    | Thinking not yet decided (no file yet)            |

Changes go through a branch and a pull request: a merge to `main` deploys the
MCP server.

## License

MIT. See [`LICENSE`](LICENSE).
