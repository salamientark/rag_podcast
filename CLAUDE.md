# rag_podcast — Claude Code Instructions

Repo-wide guidance. Subtree rules live next to the code:
`src/CLAUDE.md` (backend contracts and invariants, review-grade), one
`src/<module>/CLAUDE.md` per backend module, and `ui/CLAUDE.md` (Next.js
frontend).

`AGENTS.md` is gitignored in this repo: anything a teammate or a reviewer
must see goes in a `CLAUDE.md` or in `docs/`, never only there.

## Codebase orientation

Before exploring the tree, read the codemaps in `docs/CODEMAPS/`. Prefer the
relevant codemap over grepping when getting your bearings:

| File              | Scope                                                              |
| ----------------- | ------------------------------------------------------------------ |
| `architecture.md` | Layers, entry points, module map, request and data flow            |
| `pipeline.md`     | Processing stages, CLI flags, per-stage reads and writes, failures |
| `data.md`         | Postgres schema, migrations, Qdrant collection, file and key layout |
| `dependencies.md` | External services, env vars, packages, CI and deploy               |
| `testing.md`      | Test layout, markers, fixtures, what is and is not covered         |

The codemaps say _where_ things are. The module `CLAUDE.md` files say _why_
and carry the contracts; they are the deep layer. Load one when you are about
to change that module.

Refresh the codemaps with `/update-codemaps` after a structural change (new
module, new stage, new table or column, new env var, new external service).
Update rules: `docs/CODEMAPS/README.md`.

## Where work goes

- **`src/`** — Python backend. Two runtimes share it: the offline pipeline
  (`python -m src.pipeline`, run by hand, writes Postgres, Qdrant and the
  bucket) and the MCP server (`python -m src.mcp.server`, deployed on Fly.io,
  read-only over the same three stores).
- **`ui/`** — Next.js frontend (episode pages and player). Stateless: no
  login and no database. It talks to the MCP server and never imports from
  `src/`.
- **`scripts/`** — one-off operator tools (migration, reprocessing, RAGAS
  evaluation). Not imported by `src/`, not shipped in the image.
- **`alembic/`** — schema migrations for the backend Postgres.

The Docker image ships `src/` only. Code the MCP server needs at runtime must
live there.

## Commands

```bash
uv run pytest                       # unit tests: hermetic, no network, no database
uv run pytest -m integration        # needs real Postgres / Qdrant / bucket
uv run pytest --cov                 # same, with coverage and the CI floor
uv run ruff check . && uv run ruff format --check .
uv run alembic upgrade head         # migrate the database BACKEND_URL points to
uv run -m src.pipeline --podcast "<name or slug>" --limit 1 --dry-run
uv run -m src.mcp.server            # MCP server on 127.0.0.1:9000
cd ui && pnpm dev                   # frontend
cd ui && pnpm biome check .
```

## Testing

- Every new function with logic gets a unit test in the same change. Fix a bug
  by first writing the test that fails.
- Unit tests are the default and must stay hermetic: no network, no database,
  no API key. Anything else is marked `integration` (real stores) or `live`
  (paid model APIs) and stays out of CI.
- Coverage: 80% or more on new and changed code. The whole-repo floor is
  enforced by CI (`fail_under` in `pyproject.toml` § `tool.coverage.report`);
  raise it when coverage rises, never lower it to make a change pass.
- Layout, fixtures and the list of untested modules: `docs/CODEMAPS/testing.md`.

## Code size rules

For `src/` and `scripts/`: **source files ≤ 600 lines, functions ≤ 100
lines.** When a change pushes a file past the limit, split it in the same
change with behaviour-preserving moves.

Known overage, to split the next time the file is touched:
`src/embedder/__main__.py` (660). `src/pipeline/stages.py` (592) is at the
edge: a new stage goes in its own file.

## Python conventions

- Type hints on every signature; Google-style docstrings on public functions.
- Absolute imports for local modules (`from src.db import ...`).
- Log through `src.logger`; no `print()` outside CLI `__main__` output.
- Model names come from `src/model_config.py`, never a string literal.
- No new import-time side effects (`load_dotenv()`, engine creation, reading
  key files). The existing ones are listed in `src/CLAUDE.md` § "Known
  Broken / Tech Debt"; they are debt, not precedent.

## Formatting

`*.py` files are formatted by a `PostToolUse` hook (`.claude/settings.json`):
`uv run ruff format` + `uv run ruff check --fix`. The hook only fires on
Edit/Write tool calls; a file changed any other way is formatted by hand.

The same pair runs on staged Python files in `.githooks/pre-commit`. Enable it
once per clone:

```bash
git config core.hooksPath .githooks
```

## Secrets and data

- Secrets live in the gitignored `.env`; `.env.example` is the committed
  template. A new variable is added to `.env.example` and to
  `docs/CODEMAPS/dependencies.md` in the same change.
- Production secrets are Fly secrets (`fly secrets set`), listed in the
  header of `fly.toml`.
- `data/`, dumps, CSV exports, logs and traces may hold production data and
  are gitignored. Never commit them and never paste their content into a
  tracked file.

## Git workflow

- Conventional commits: `feat`, `fix`, `refactor`, `docs`, `test`, `chore`,
  `perf`, `ci`.
- Never force push a branch that exists on the remote.
- A green push to `main` deploys the MCP server to Fly.io (`deploy.yml` runs
  after `CI` succeeds). Treat a merge to `main` as a production deploy.
