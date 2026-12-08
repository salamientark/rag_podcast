# docs/ — documentation rules

Loads when working under `docs/`. Also holds the template for the `CLAUDE.md`
files of other directories.

Where each kind of fact goes: root `CLAUDE.md` § "Where a fact goes".

## Dated and living documents

- **Living** (no date in the name): `CLAUDE.md`, `CONTEXT.md`,
  `docs/CODEMAPS/*.md`. Always describe the current state. When one disagrees
  with the code, the code is right and the document is fixed in the same change.
- **Dated**: everything in `docs/brainstorm/`, `docs/specs/`, `docs/reports/`
  and `docs/adr/`. Named `YYYY-MM-DD_kebab-slug.md`, the date being the day the
  file was created. True as of that date, not necessarily today.
- A dated file is never renamed or moved: other files link to its path.
- Documents about the same topic share the same slug across directories
  (`specs/2026-12-04_hindsight-spike.md`, `reports/2026-12-07_hindsight-spike.md`),
  so a listing of the directories is the index. Find a document by its name
  before opening any.
- Every dated file starts with its title, then a `Status:` line (except
  reports) and a `Links:` line giving related documents as paths from `docs/`.

| Directory     | `Status:` values                     |
| ------------- | ------------------------------------ |
| `brainstorm/` | `open`, `closed`                     |
| `specs/`      | `draft`, `active`, `done`, `dropped` |
| `reports/`    | none: a report is final when written |
| `adr/`        | `accepted`, `superseded by <file>`   |

- List what is open with `grep -L "^Status: done" docs/specs/*.md` rather than
  reading the files.
- Once a dated file is closed (`closed`, `done`, `dropped`, `accepted`, or any
  report), only its `Status:` line changes. New thinking is a new dated file
  that links back. An ADR is never edited to reverse itself: the reversal is a
  new ADR, and the old one becomes `superseded by`.
- A handoff to another session is a spec.
- A brainstorm is not a brief: an agent is given a spec, never a brainstorm,
  because every idea in a brainstorm would be read as a requirement.
- Raw data behind a report (dumps, model outputs, judge batches) goes in a
  directory with the same name as the report, without `.md`, next to it. Those
  directories are ignored by git (`docs/reports/*/`): they are large and may
  hold transcript text. The report carries the numbers and the method.
- An ADR is written only for a decision that is hard to reverse, surprising
  without its context, and the result of a real trade-off.

## Directory `CLAUDE.md` files

Each module under `src/` gets its own `CLAUDE.md`, and `src/CLAUDE.md` will hold
the contracts that span modules. None exists today: they were all deleted on
2026-12-08 and are rebuilt from scratch. A module gets its file in the change
that reworks it, not before, because such a file loads automatically and is
trusted as current.
`ui/CLAUDE.md` is the frontend's.

Template, at most 60 lines:

```md
# <module>

<One or two sentences: what it is responsible for, and what it is not.>

## Contracts
Rules other modules rely on. Each one checkable against the code.

## Gotchas
Non-obvious behaviour that cost someone time. One line each, with the reason.

## Decisions
Links to the ADRs that shaped this module. Links only.
```

- A section with nothing in it is left out.
- Not in these files: file listings and entry points (codemap), what a function
  does (docstring), usage examples (tests), env vars (`docs/CODEMAPS/dependencies.md`),
  rationale and history (ADR), vocabulary (`CONTEXT.md`).
- A contract changes in the same change as the code that changes it.
