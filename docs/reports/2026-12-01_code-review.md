# Code review of 2026-12-01

Frozen on 2026-12-08 when filed as a report: the boxes below are no longer
ticked. Paths are those of the day of the review; the `CLAUDE.md` and
`README.md` files under `src/` it names were deleted on 2026-12-08.

Issues found by the code review of 2026-12-01 (branch `feat/s3-neutral-storage`
plus the whole codebase). One line per issue: tick the box when it is fixed and
add the commit or PR next to it.

Status: `[x]` fixed, `[ ]` open. Severity: C critical, H high, M medium, L low.

## To do right after merging

- [x] Apply the migration (revision `c41d7a9e2b10`, the two uniqueness
  constraints on `episodes`). Applied to the Supabase database on 2026-12-01.
- [x] Rotate the Postgres password. Done on 2026-12-01 from the Supabase
  dashboard (SQL `ALTER ROLE` is refused on this project; the project belongs
  to the `salamientark` organisation). `.env`, `ui/.env.local` and the Fly
  secret `BACKEND_URL` hold the new one; the old one is rejected.
- [ ] Check in the GitHub settings that `FLY_API_TOKEN` is still set: the deploy
  job now starts from the CI workflow, not from the push.

## Decisions

- **Episode number** = position of the episode in its podcast's history, oldest
  first, starting at 1 (`Episode.episode_id`). It is not the number printed in
  the title: titles are numbered differently in each show and recent ones have
  no number at all. This is the only numbering that works for any podcast.
  A number is never reassigned, and a new episode never takes a number that
  would break date order. Rules are in `src/ingestion/episode_numbering.py`.
- **Podcasts are data, not code.** The MCP tools resolve a name or slug through
  the database; nothing lists podcasts in the source. Adding a feed means
  creating the podcast row and syncing it.
- **Embedding model: move to `voyage-4`, not yet.** See E1 below.

## Pipeline rework (deferred, to do together)

All of these are in `src/pipeline/` or the stages it calls.

- [ ] P1 (H) `--force` turns on every stage, even with `--stages embed`, so
  transcription and summaries are paid again. `orchestrator.py:188-212`. The
  stage list should come from `--stages` only; `--force` should mean "redo the
  selected stages".
- [ ] P2 (H) `--full` processes only 5 episodes: `__main__.py:441-448` passes
  `limit=None` and `orchestrator.py:72-73` turns that into the default of 5.
- [ ] P3 (H) Stage writes can go backwards. `update_episode_in_db`
  (`db/database.py`) writes whatever stage it is given, so a forced run or a
  failure can move an `EMBEDDED` episode to `AUDIO_DOWNLOADED` or `ERROR` while
  its vectors are live. Put a forward-only guard in that function, with an
  explicit opt-out for reconciliation.
- [ ] P4 (H) `--force` re-transcribes but the embedding stage then reuses the
  old vectors from Qdrant or the `.npy` cache (`embedder/embed.py:342-374`).
  A forced run must delete the episode's points and cache first.
- [ ] P5 (H) One failed cloud upload stops the whole run
  (`stages.py:141-205`): no per-episode error handling in the download stage.
- [ ] P6 (H) The summary stage blocks embedding (`stages.py:399-470`): an
  episode without a summary is dropped before the embedding stage, and
  `--no-cloud` makes the stage raise.
- [ ] P7 (H) A partial mp3 left at the final path counts as downloaded
  (`ingestion/audio_scrap.py:208-264`). Download to `*.part`, check the size,
  then rename.
- [ ] P8 (M) Any exception sets `ERROR`, including a provider outage, and
  `ERROR` episodes are skipped by later runs. Retry transient errors first.
  Partly done: the Gemini, Voyage and OpenAI clients now have retry
  (`PROVIDER_MAX_ATTEMPTS`) and a timeout, but an exhausted Gemini or Voyage
  retry still sets terminal `ERROR`, so this stays open; uploaded Gemini files are never
  deleted.
- [ ] P9 (M) The embedding stage's "no transcript" skip is not counted in the
  run summary (`stages.py:527-532`).
- [ ] P10 (M) `@log_function` on the async `run_pipeline` logs "0.00s" and never
  sees its exceptions (`logger/logging_decorator.py:130-169`).
- [ ] P11 (H) The embedder CLI (`embedder/__main__.py`) is broken: wrong keyword
  to `check_episode_exists_in_qdrant`, no chunking, payload missing required
  fields. Make it call `process_episode_embedding` or delete it.

## Embeddings

- [ ] E1 (H) Switch to `voyage-4` and re-embed. Do it in one go, never half:
  1. add `voyage-4` to `VOYAGE_LIMITS` (`chunker/token_counter.py`);
  2. create a new Qdrant collection (new vector space, do not mix);
  3. re-embed every transcribed episode into it. About 10M tokens for the 314
     episodes embedded today; the first 200M tokens of `voyage-4` are free;
  4. set `VOYAGE_EMBEDDING_MODEL=voyage-4` and `QDRANT_COLLECTION_NAME` to the
     new collection, locally and in the Fly secrets, at the same time.
  Until step 4 nothing changes: queries and vectors both use `voyage-3.5`.
- [ ] E2 (H) Nothing records which model produced a vector. The `.npy` cache
  name and the Qdrant payload hold the dimension only, so a model change reuses
  old vectors silently (`embedder/embed.py:323-370`). Add `embedding_model` to
  the payload and the cache file name. Do this with E1.
- [x] E3 (C) Re-running the embedding of an episode added duplicate vectors:
  point ids were random. They are now derived from the episode uuid and the
  chunk index (`db/point_ids.py`). Points uploaded before this keep their old
  ids; E1 replaces them all.
- [ ] E4 (H) Chunks are uploaded one request at a time, and a failed read of
  Qdrant is treated as "not embedded" (`db/qdrant_client.py`). Upload an
  episode's chunks in one upsert, let read errors stop the stage, and check the
  chunk count against `total_chunks` before calling an episode embedded.
- [ ] E5 (M) When the cache has a different chunk count than the transcript,
  texts and vectors are paired by truncating (`embed.py:397-410`). Discard the
  cache and re-embed instead.

## Ingestion and database

- [x] D1 (C) A new episode could take the number of an existing one when a feed
  dropped old items, and inherit its transcript and vectors. Numbers are now
  kept, with uniqueness enforced by the database (migration above).
- [ ] D2 (M) Episodes are recognised by audio URL only. If a host changes its
  URLs, every episode is inserted again under new numbers. Store the RSS
  `<guid>` in a new column and match on it first.
- [x] D3 (H) The database URL, password included, was logged on every start
  (`db/database.py`). Logging of that argument is off. Rotation: see top.
- [ ] D4 (M) `src/db/database.py` reads the environment, builds the engine and
  raises at import time. Tests work around it with a placeholder
  (`tests/conftest.py`). Build the engine on first use.
- [ ] D5 (M) Publication dates lose their timezone (`sync_episodes.py:101-104`),
  so date lookups can be a day off around midnight.
- [ ] D6 (M) Audio downloads follow any URL from the feed, with no size limit
  and no check against private addresses (`audio_scrap.py:226-235`).
- [ ] D7 (L) `declarative_base` import is deprecated (`db/models.py`).
- [ ] D8 (L) `--dry-run` of the sync prints "Would add as ID n" for every item
  of the feed: it does not skip known episodes or apply the numbering rules, so
  the preview differs from a real run (`sync_episodes.py`).

## MCP server and query

- [x] M1 (L) Podcasts were hardcoded in three tools and in the prompt. Now read
  from the database; new `list_podcasts` tool.
- [x] M2 Asking about one episode by number: `ask_podcast`, `get_episode_info`
  and `get_episode_summary` take `episode_number`; `list_episodes` returns it.
- [ ] M3 (M) No summaries exist: `summary_path` is empty for every episode, so
  `get_episode_summary` always answers "no summary stored". Depends on P6.
- [ ] M4 (M) No upper bound on token lifetime: a token without `exp` is valid
  forever (`mcp/config.py:33-38`). Reject tokens with no `exp` or a long one.
- [ ] M5 (M) No rate limit and no length limit on `question`; every call costs
  a Voyage and a Cohere request.
- [ ] M6 (M) `get_episode_info` returns the whole database row, storage URLs
  and local paths included. Return a fixed list of public fields.
- [ ] M7 (M) Tools run blocking database, S3 and Cohere calls on the event
  loop; one slow call freezes every client and the health check. No timeouts
  on the S3, Qdrant and Cohere clients.
- [x] M8 (M) `ask_podcast` re-raises errors and `mask_error_details` is not
  set, so internal messages (hosts, bucket names) reach clients. Fixed:
  `mask_error_details=True` on the server (`src/mcp/config.py`).
- [ ] M9 (M) "Latest episodes" sorting compares episode numbers across
  podcasts and only reorders the 5 chunks already picked
  (`query/postprocessors.py:112-119`). Sort on `publication_date`.
- [ ] M10 (M) Transcript text is returned to the client model with no
  delimiters, so text inside an episode can pass for instructions.
- [ ] M11 (L) `scripts/node-mcp` mints one 1-minute token at start and reuses
  it, and targets a different transport than the server uses.

## UI (`ui/`, deploy paused)

- [x] U1 (C) Server actions had no login or ownership check
  (`app/(chat)/actions.ts`).
- [ ] U2 (H) Each guest account gets its own daily limit and creating one is
  free, so the limit does not bound spending (`lib/db/queries.ts:74-89`).
- [ ] U3 (H) The requested chat model is not checked against the user's
  entitlements; the schema still accepts a model id that no longer exists
  (`api/chat/schema.ts:26`).
- [ ] U4 (H) The MCP client is not closed when a stream errors or is aborted
  (`lib/messages.ts:84-150`).
- [ ] U5 (H) Document route: unvalidated body, crash on a missing document,
  ownership checked on the first row only (`api/document/route.ts`).
- [ ] U6 (M) Same family in the suggestions, vote, history and chat-delete
  routes: missing validation, missing `userId` in queries, crash on unknown id.
- [ ] U7 (M) File upload: public, client-declared type only, open to guests.
- [ ] U8 (L) `lib/ai/models.test.ts` imports a file that does not exist, so
  `tsc --noEmit` fails. Unused template tools (`get-weather`, `poker-solver`).
- [ ] U9 (L) Delete `ui/.env.local.bak` (a stray copy of secrets).

## Deploy, CI and repository

- [x] R1 (H) Deploy ran on every push to `main` without waiting for tests.
  It now runs after a green CI run on `main`; a newer push cancels the older
  CI run, so an old commit cannot be deployed over a newer one. The deploy job
  also skips a commit that is no longer the tip of `main` (a CI run re-run
  from the Actions page).
- [x] R2 (H) The untracked `fly-deploy.yml` (generated by `fly launch`) would
  have deployed a second time, with two machines. Removed.
- [x] R3 (M) Dumps, logs, traces and CSV exports in the repository root were
  not ignored. `.gitignore` covers them.
- [ ] R4 (H) Coverage is around 5%: storage, model config, numbering and
  podcast lookup are tested; pipeline, database, embedder, query and MCP tools
  are not. `pytest-cov` is not installed and CI has no coverage threshold.
- [ ] R5 (M) `tests/test_elevenlabs_preprocess.py` (untracked) imports a module
  that does not exist and stops test collection locally.
- [ ] R6 (M) No `[tool.ruff]` section: only the default rules run.
- [ ] R7 (M) Unpinned build inputs: `uv:latest` in the Dockerfile,
  `setup-flyctl@master` in the workflow.
- [ ] R8 (M) The image start command writes the JWT public key with `echo` and
  starts even when `PUBLIC_KEY_PEM` is empty. Fail fast instead.
- [ ] R9 (M) 512 MB may be too little for the server's imports. Not measured.
- [ ] R10 (L) `python-jose` is a dependency nobody imports; `ruff` is a runtime
  dependency. Run `pip-audit` once.
- [ ] R11 (L) Documentation that no longer matches the code: `src/CLAUDE.md`
  and `src/db/CLAUDE.md` describe SQLite and `DATABASE_URL` (it is PostgreSQL
  and `BACKEND_URL`), chunk size is given as 30000 tokens (it is 4000),
  reranking as BGE-M3 (it is Cohere), `src/mcp/CLAUDE.md` describes a
  `query_db` tool that no longer exists, `BUCKET_REGION` is missing from the
  environment list.
