# CODEMAPS

Orientation maps for the repo, maintained with the `update-codemaps` skill.

- **Lean layer**: the `*.md` files in this directory. Terse maps: entry
  points, modules, stages, tables, env vars, deployments. Target 500 to 2,000
  tokens each. A refresh keeps each map's size roughly flat.
- **Deep layer**: the `CLAUDE.md` next to the code (`src/CLAUDE.md`,
  `src/<module>/CLAUDE.md`, `ui/CLAUDE.md`). Contracts, rationale, gotchas.
  There is no `deep/` directory here: the repo is small enough that the module
  files do that job.

Maps today: `architecture.md`, `pipeline.md`, `data.md`, `dependencies.md`,
`testing.md`.

## Which layer to load

Load a **lean** map by default: orientation, "where does X live", planning a
change that crosses modules.

Load a module **`CLAUDE.md`** only when:

1. you are about to modify files in that module,
2. you are debugging behaviour inside it, or
3. the lean map does not answer the question.

## Update rules

- A lean map states where things are and how they connect. Rationale, history
  and gotchas go to the module `CLAUDE.md`, not here.
- A lean map may be regenerated from a fresh scan. Detail removed from it must
  land in the matching module `CLAUDE.md`, never just be deleted.
- Each map starts with a header comment: generation date, files scanned, token
  estimate (characters / 4). Update it on every refresh.
- A statement in a map must be checkable against the code. When code and map
  disagree, the code is right and the map is fixed in the same change.
- Refresh after: a new module or entry point, a new pipeline stage, a schema
  migration, a new env var or external service, a change to CI or deploy.
