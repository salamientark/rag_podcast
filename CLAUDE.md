# rag_podcast — Claude Code Instructions

Rules that apply to any change in this repo. The backend is being reworked from
its roots: this file is short on purpose and grows as rules appear.

## Where a fact goes

One home per kind of fact. Before writing something down, find its row.

| You have…                                                | It goes in                  |
| -------------------------------------------------------- | --------------------------- |
| A rule that applies to any change, anywhere in the repo  | This file                   |
| A rule that applies only under one directory             | That directory's `CLAUDE.md` |
| A term and what it means                                 | `CONTEXT.md`                |
| Where something lives, how parts connect                 | `docs/CODEMAPS/`            |
| A decision that is hard to reverse, and why              | `docs/adr/`                 |
| What to build next                                       | `docs/specs/`               |
| What a spike, an evaluation or a review found            | `docs/reports/`             |
| Thinking not yet decided                                 | `docs/brainstorm/`          |
| How one function behaves                                 | Its docstring               |

Read `CONTEXT.md` for the project's vocabulary and use its terms. Read the
relevant map in `docs/CODEMAPS/` before exploring the tree.

## Documents

Full rules: `docs/CLAUDE.md` (loads when working under `docs/`; read it before
writing a `CLAUDE.md` anywhere). The part that matters everywhere:

- A file with no date in its name (`CLAUDE.md`, `CONTEXT.md`, the codemaps)
  describes the current state. When it disagrees with the code, the code is
  right and the file is fixed in the same change.
- A file named `YYYY-MM-DD_slug.md` (everything in `docs/brainstorm/`,
  `docs/specs/`, `docs/reports/`, `docs/adr/`) is true as of that date. Find it
  by its name and its `Status:` line before opening it.
- The `CLAUDE.md` files under `src/` were deleted on 2026-12-08. A module gets
  a new one in the change that reworks it, not before: such a file loads
  automatically and is trusted as current.

## Growing this file

- This file holds rules, not descriptions. Test for a line: would an agent do
  something wrong without it? If it only informs, it belongs in a codemap.
- A rule states its reason in the same sentence, so it can be judged in a case
  it did not foresee and retired when the reason is gone.
- A rule added because of a mistake names the mistake.
- When a section here passes about 40 lines and concerns one directory, it
  moves to that directory's `CLAUDE.md` and leaves a one-line pointer here, so
  unrelated work does not pay for it. `.claude/` is ignored except
  `.claude/settings.json` (the shared format hook): nothing else the repo
  relies on goes there.

## Where work goes

- **`src/`** — Python backend. Two runtimes share it: the offline pipeline
  (`python -m src.pipeline`, run by hand, writes the stores) and the MCP server
  (`python -m src.mcp.server`, deployed on Fly.io, read-only over the same
  stores).
- **`ui/`** — Next.js frontend (episode pages and player). Stateless: no
  login and no database. It talks to the MCP server and never imports from
  `src/`.
- **`scripts/`** — one-off operator tools. Not imported by `src/`, not shipped
  in the image.
- **`alembic/`** — schema migrations for the backend Postgres.

The Docker image ships `src/` only. Code the MCP server needs at runtime must
live there.

## Commands

```bash
uv run pytest                       # unit tests: hermetic, no network, no database
uv run pytest -m integration        # needs the real stores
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
- Layout and fixtures: `docs/CODEMAPS/testing.md`.

## Code size rules

For `src/` and `scripts/`: **source files ≤ 600 lines, functions ≤ 100
lines.** When a change pushes a file past the limit, split it in the same
change with behaviour-preserving moves.

## Python conventions

- Type hints on every signature; Google-style docstrings on public functions.
- Absolute imports for local modules (`from src.db import ...`).
- Log through `src.logger`; no `print()` outside CLI `__main__` output.
- Model names come from `src/model_config.py`, never a string literal.
- No new import-time side effects (`load_dotenv()`, engine creation, reading
  key files): they make a module impossible to import in a hermetic test. The
  existing ones are debt, not precedent.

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
- `./sync_env.sh` builds `.env` from `.env.example` and Bitwarden, so a
  variable missing from `.env.example` never reaches a generated `.env`: add
  it to the template, not to `.env` by hand.
- Production secrets are Fly secrets (`fly secrets set`), listed in the
  header of `fly.toml`.
- `data/`, dumps, CSV exports, logs and traces may hold production data and
  are gitignored. Never commit them and never paste their content into a
  tracked file.

## Git workflow

- Never push to `main` directly. Every change goes through a branch and a pull
  request: a green push to `main` deploys the MCP server to Fly.io (`deploy.yml`
  runs after `CI` succeeds), so a merge to `main` is a production deploy.
- Conventional commits: `feat`, `fix`, `refactor`, `docs`, `test`, `chore`,
  `perf`, `ci`.
- Never force push a branch that exists on the remote.
