# CODEMAPS

Orientation maps for the repo, maintained with the `update-codemaps` skill. A
map says where things are and how they connect. It holds no rule, no rationale
and no history: those have their own place (root `CLAUDE.md` § "Where a fact
goes").

Maps today: `architecture.md`, `pipeline.md`, `data.md`, `dependencies.md`,
`testing.md`. Target 500 to 2,000 tokens each.

## When to load one

Before exploring the tree: orientation, "where does X live", planning a change
that crosses modules. Prefer the relevant map over grepping.

## Update rules

- Every statement in a map must be checkable against the code. When code and
  map disagree, the code is right and the map is fixed in the same change.
- A map is refreshed in the change that alters what it describes: a new module
  or entry point, a new pipeline stage, a schema migration, a new env var or
  external service, a change to CI or deploy. During the rework of the backend
  the maps follow the code change by change; they are not rebuilt at the end.
- A map may be regenerated from a fresh scan. Its size stays roughly flat.
- Each map starts with a header comment: generation date, files scanned, token
  estimate (characters / 4). Update it on every refresh.
- Map files are not dated in their name: a map is always the current state.
