# Handoff: switch podcast search to Hindsight

Status: active
Links: adr/2026-12-07_hindsight-over-qdrant.md, reports/2026-12-07_hindsight-spike.md, specs/2026-12-04_hindsight-spike.md

Written 2026-12-07. For the next session. Read the whole file before starting.

## Goal

Replace the current search stack (Qdrant + Voyage embeddings + Cohere rerank)
with Hindsight, for all podcasts, in the offline pipeline and in the MCP server.

**The switch is decided.** The owner made the call on 2026-12-07, against the
spike report's recommendation. Do not reopen "Qdrant or Hindsight". The owner's
reasoning: the spike ran Hindsight with weaker local models and it still tied
Qdrant on answer support with a third of the text; with the same models as
Qdrant it should be better, and a higher cost is accepted.

Done means: every podcast is searchable through Hindsight, the MCP tools answer
from it in production at an acceptable latency, and Qdrant is no longer read.

## Read first

- `CLAUDE.md`, `CONTEXT.md` and the codemaps in `docs/CODEMAPS/`. The
  `CLAUDE.md` files under `src/` were deleted on 2026-12-08; each module gets a
  new one in the change that reworks it.
- `docs/reports/2026-12-07_hindsight-spike.md`: what was measured and what was
  not.
- `scripts/hindsight_spike/HINDSIGHT_NOTES.md` on branch `spike/hindsight`:
  how Hindsight 1.3.1 behaves, with what was tested and what is docs-only.
- Hindsight docs. It releases about weekly and its API moves: **read the
  current docs before writing code and pin the version.**
  - Configuration: https://hindsight.ai/oss/developer/configuration
  - Retain: https://hindsight.ai/oss/developer/api/retain
  - Recall: https://hindsight.ai/oss/developer/api/recall
  - Knowledge banks: https://hindsight.ai/oss/developer/knowledge-banks
  - Installation: https://hindsight.ai/oss/developer/installation

## Workspace

- Branch `feat/hindsight-search`, created from `main`, in the worktree
  `.claude/worktrees/hindsight-search`. Nothing is on it yet.
- Spike code is on `spike/hindsight` (commit `80e5226`), worktree
  `.claude/worktrees/hindsight-spike`, not merged and not pushed. It is
  throwaway quality. Reuse by copying what is needed, not by merging the branch:
  - `scripts/hindsight_spike/docker-compose.hindsight.yml`: pinned local
    instance (image tag `1.3.1`, ports on 127.0.0.1, named volumes).
  - `hindsight_client.py`, `hindsight_usage.py`: REST client over `httpx`
    (a transitive dependency today: add it to `pyproject.toml` if the client
    moves into `src/`), wait for processing through the operations list, token
    and cost accounting.
  - `ingest_hindsight.py`, `query_hindsight.py`, `run_baseline.py`: runners.
  - `metrics.py`, `questions.py`, `score.py`, `judge_set_b.py`, and the tests
    `tests/test_hindsight_spike_*.py` (none covers `judge_set_b.py`): the
    evaluation. Keep it working; it is how each step below is checked.
- A stopped container `rag-podcast-hindsight` and two volumes exist on this
  machine: `rag-podcast-hindsight-data` (three banks holding episodes 461, 462,
  464, 468, 469 of Le rendez-vous Jeux) and `rag-podcast-hindsight-models`
  (4.2 GB, includes bge-m3, slow to download again). Start it from the spike
  worktree: `docker compose --env-file ../../../.env -f
  scripts/hindsight_spike/docker-compose.hindsight.yml up -d` (the `.env` of
  the main checkout).
- `data/` and `.env` exist only in the main checkout, not in worktrees.

## What the spike established

Five episodes, 43 ordinary questions (set A), 26 cross-episode questions (set B).

| | Qdrant | Hindsight `verbatim` | Hindsight knowledge bank |
| --- | --- | --- | --- |
| Set A, hit in top 5 | 90.7% | 72.1% | 74.4% |
| Set A, hit in top 10 | 93.0% | 90.7% | 86.0% |
| Set B, supporting episodes in top 10 | 97.4% | 91.7% | 76.9% |
| Set B, answer claims supported | 78.4% from 20k tokens | 74.3% from 7k tokens | 53.5% from 4.7k tokens |
| Query time, median | 4.8 s | 54 s | 0.18 s |

Facts to build on:

- The Hindsight side used `BAAI/bge-m3` embeddings and the `hs-rerank-1`
  reranker, both local on CPU. The Qdrant side uses `voyage-3.5` and Cohere
  `rerank-v3.5`. Hindsight with the hosted pair was **never run**.
- The 54 s query time comes from the local reranker on CPU.
- The memory bank in `verbatim` mode (one LLM call per chunk) and in `chunks`
  mode (no LLM) scored the same on set A and on set B episode coverage. Set B
  answer support was judged for `verbatim` only. Paid extraction has shown no
  benefit so far.
- The knowledge bank is fast and clearly worse on cross-episode questions.
- Ingest in `verbatim` costs about $0.03 to $0.05 per episode at list price
  with `gemini-3.1-flash-lite`, 4 to 5.5 minutes per episode one call at a time.
- Hindsight recall has no top-k, only a token budget; the caller trims.
- One rate-limited chunk fails the whole episode at ingest, with no partial
  resume. `HINDSIGHT_API_RETAIN_LLM_MAX_CONCURRENT=1` avoids it on a
  rate-limited key.
- `GET /banks/{bank}/stats` is cached and stale; wait on the operations list.
- Observations, `concise` mode and episode dates were not tested.

## Open inputs from the owner

Ask once at the start. Use the default if there is no answer.

| Input | Default until the owner says otherwise |
| --- | --- |
| Where Hindsight runs in production | Not decided. Propose options with cost before building (see step 5). The current Fly machine is 1 shared CPU and 512 MB: it cannot host Hindsight |
| Embeddings and reranker | Voyage `voyage-3.5` and Cohere `rerank-v3.5`, the owner's stated intent, if Hindsight supports them (step 1) |
| Extraction mode | `chunks` (no LLM), since `verbatim` showed no gain where both were measured; step 2 measures the answer support of `chunks` against `verbatim` |
| LLM for extraction, if any | Gemini, cheapest flash model the key can call. The key in `.env` is on the free tier (15 requests a minute); a paid key is needed for a full ingest |
| Cohere key | The key in `.env` is a trial key, 10 calls a minute. Production needs a paid key whatever the search system |
| Spend ceiling | None set: measure on the 5 spike episodes, project, then wait for the owner's word before a full ingest |
| What happens to Qdrant | Keep the collection untouched and readable until the owner confirms the cutover |

No Hindsight Cloud or other new hosted service without the owner's word: it
would send transcripts to a new third party.

## Steps

1. **Confirm the model setup.** From the current docs, find out whether
   Hindsight accepts Voyage as embedding provider and Cohere as reranker
   (directly or through a gateway such as LiteLLM). If Voyage is not supported,
   stop and give the owner the alternatives: the decision rests on "same models
   as Qdrant".
2. **Prove the owner's hypothesis before migrating data.** New bank on the 5
   spike episodes with the hosted models, then rerun set A and set B with the
   spike scripts against the numbers above. Record hit at 5, hit at 10, answer
   support and latency. If it does not at least match Qdrant, report that
   plainly to the owner before going further; the decision stays theirs.
   Also run observations or `concise` once here if cheap, to settle the
   extraction mode.
3. **Episode dates.** Only episode 461 of the five has a date in
   `data/episodes.csv`. The Postgres `episodes` table has `published_date`
   (`src/db/models.py`). Ingest every episode with its date.
4. **Design the integration**, then get the owner's agreement before coding:
   - Pipeline: a Hindsight ingest stage. `src/pipeline/stages.py` is at 584
     lines (limit 600), so the new stage goes in its own file. It must be idempotent
     (`document_id` = podcast slug plus episode number) and must survive a
     failed episode. Decide whether it replaces the `embed` stage or follows
     it: episode selection (`src/pipeline/orchestrator.py`,
     `src/pipeline/__main__.py`) and the readiness check of `ask_podcast`
     (`src/mcp/tools/ask_podcast.py`) test `ProcessingStage.EMBEDDED`, and a new
     `ProcessingStage` value is a Postgres enum change, so an alembic migration.
   - Query: `PodcastQueryService` in `src/query/service.py` is the seam; the MCP
     tools call it. Keep its output contract so the MCP tools and the UI do not
     change. Decide what happens to the temporal sort and to the podcast and
     episode filters (Hindsight filters by tag). The cutover setting belongs with
     the `QDRANT_*` settings in `src/query/config.py`;
     `tests/test_query_service.py` is the contract test. Qdrant is also named or
     used directly in `src/mcp/prompts.py` (prompt text), `src/query/__main__.py`
     (chat CLI), `scripts/reset_episodes.py` (deletes an episode's points) and
     `docker-compose.yml`.
   - Config: model names go in `src/model_config.py`, new variables in
     `.env.example` and `docs/CODEMAPS/dependencies.md`, production secrets in
     the header of `fly.toml`.
5. **Production hosting.** Hindsight is stateful: PostgreSQL inside the
   container, a data volume, a model volume if anything runs locally. Give the
   owner two or three options with monthly cost (a separate Fly app with a
   volume and enough memory, or another host), and say what the MCP server
   needs to reach it privately.
6. **Full ingest.** All podcasts. Qdrant holds 2,207 chunks: Le rendez-vous
   Tech 1,235, Le rendez-vous Jeux 588, The Phileas Club 384. Measure on a few
   episodes, project cost and time, respect the ceiling.
7. **Cutover.** Behind a setting, so the server can go back to Qdrant without a
   deploy of old code. Compare both on the question sets one last time, then
   switch. Qdrant removal is a later, separate change.
8. **Docs.** Codemaps (`/update-codemaps`) and a new `CLAUDE.md` for each
   module reworked. The reason for the switch is already recorded in the ADR
   linked at the top.

## Known problems to carry in

- **Query latency** must be solved before the MCP server depends on Hindsight.
  A hosted reranker should remove most of the 54 s; measure it in step 2.
- **Transcript defects** hurt any search system: episode 468 contains its
  middle block three times; speaker labels in 461, 462 and 464 are often wrong.
  Out of scope here unless the owner asks; mention them.
- **The question sets are small and partly unreviewed.** Set A:
  `data/le-rdv-jeux_testset.csv`, questions in English, ids 34 and 35 unusable.
  Set B: `docs/reports/2026-12-07_hindsight-spike/set_b_verified.jsonl`, in French,
  checked by a second agent, not by the owner. Differences of two or three
  questions are noise.
- **The spike judge was Claude subagents**, because the Gemini free tier could
  not carry the load. With a paid key, `judge_set_b.py` can run as written.
- **Version drift.** The spike pinned 1.3.1. Check the changelog before
  upgrading, and pin again.

## Limits

- `data/` holds production data. Never commit it, never paste transcript text
  into a tracked file. `docs/reports/2026-12-07_hindsight-spike/` holds
  transcript text and is ignored by git (`docs/reports/*/`).
- A merge to `main` deploys the MCP server to Fly.io. No merge and no push
  without the owner's word.
- Production Qdrant Cloud, Postgres and the bucket are read only for this work
  until the owner approves the cutover. `.env` points to **production** Qdrant;
  the local `rag_podcast_qdrant` container is empty.
- Paid calls: LLM extraction, Voyage, Cohere, any judge model, any new hosting.
  Keep a running total and stop at the ceiling.
- Project rules apply to everything under `src/`: tests first, 80% coverage on
  new code, files of 600 lines at most, no import-time side effects.
