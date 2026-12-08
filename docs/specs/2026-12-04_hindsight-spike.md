# Handoff: Hindsight spike

Status: done
Links: reports/2026-12-07_hindsight-spike.md

Written 2026-12-04. For one agent working alone. Read the whole file before starting.

Filed here on 2026-12-08. The body is unchanged and names the paths of the day
it was written: `docs/hindsight-spike/REPORT.md` is now
`docs/reports/2026-12-07_hindsight-spike.md`, and the `CLAUDE.md` files under
`src/` it names were deleted on 2026-12-08. The report is now tracked, against
what the body asks: it holds no transcript text, and its raw data stays
untracked.

## Goal

Find out, with numbers from our own data, whether Hindsight can replace the
current search stack (Qdrant + Voyage embeddings + Cohere rerank) for podcast
transcripts. The owner will keep **one** system, not both. Your output is a
report the owner can decide from. You do not make the switch.

## Open inputs from the owner

Not answered yet. Ask once at the start; use the default if there is no answer.

| Input | Default until the owner says otherwise |
| --- | --- |
| LLM provider and model Hindsight uses at ingest | Gemini, cheapest current flash model, key `GEMINI_API_KEY` from `.env` |
| Spend ceiling for the whole spike | None set: ingest at most 5 episodes, report cost per episode, then wait |
| Hindsight instance | Local, in Docker. The owner's remote instance was unreachable on 2026-12-04 |

Do not use Hindsight Cloud or any other hosted service without the owner's word:
it would send transcripts to a new third party.

## Background you need

- Hindsight (hindsight.ai, open source, MIT) has two stores.
  - **Memory bank**: `retain` text, then `recall`. Retain has extraction modes.
    `concise` (default) rewrites text into facts. `verbatim` keeps each chunk as
    written and uses an LLM only for entities and dates. `chunks` makes no LLM
    call at all.
  - **Knowledge bank**: files kept as they are, about 512-token passages, vector
    plus keyword search, optional reranker. Enabled by default since 1.3.0
    (late November 2026), so it is very new.
- The owner does **not** need a time position in search results. Do not spend
  effort on timestamps.
- Web research done on 2026-12-04 found no independent test of Hindsight on long
  documents. Vendor benchmarks could not be confirmed. Independent tests of
  other fact-extracting memory systems found plain vector search equal or
  better at much lower cost, while graph layers did better on questions that
  span documents or time. This spike exists because nothing published settles
  it.
- Hindsight releases about weekly and its API moves. **Read the current docs
  before writing code; do not trust the names in this file.** Pin the version
  you install and write it in the report.
  - Quick start: https://hindsight.ai/oss/developer/api/quickstart
  - Retain: https://hindsight.ai/oss/developer/api/retain
  - Recall: https://hindsight.ai/oss/developer/api/recall
  - Configuration (extraction modes, models): https://hindsight.ai/oss/developer/configuration
  - Knowledge banks: https://hindsight.ai/oss/developer/knowledge-banks
  - Installation: https://hindsight.ai/oss/developer/installation

## What is on this machine

- Podcast for the spike: **Le rendez-vous Jeux**. 77 episode folders in
  `data/Le rendez-vous Jeux/transcripts/episode_NNN/`. Use the
  `formatted_episode_NNN.txt` file: a `**Speakers:**` header, then turns written
  `[HH:MM:SS] **Name:** text`. About 90 KB per episode. The language is French.
- Question set: `data/le-rdv-jeux_testset.csv`, 51 rows. Columns used here:
  `user_input` (question), `reference_contexts` (transcript text the answer comes
  from), `reference` (expected answer).
- Baseline: `src/query/service.py`, `PodcastQueryService.query(...)`, with a
  podcast filter. Call it directly from Python; do not go through the MCP server.
  It needs `VOYAGE_API_KEY`, `COHERE_API_KEY` and the Qdrant settings from `.env`.
  A local Qdrant container (`rag_podcast_qdrant`) is running.
- Docker is installed. About 138 GB of disk and 16 GB of memory were free. The
  full Hindsight image is about 4.5 GB.
- `scripts/evaluate_ragas.py` exists but reads answers from Langfuse traces,
  which the project no longer produces. **Do not build on it.** Use the plan below.

Before anything else, read `CLAUDE.md`, `src/CLAUDE.md` and
`src/query/CLAUDE.md`.

## Steps

1. **Workspace.** New branch `spike/hindsight` from `main`, in a worktree at
   `.claude/worktrees/hindsight-spike`. Code goes in `scripts/hindsight_spike/`.
   Change nothing under `src/`, `ui/` or `alembic/`.
2. **Baseline check.** Confirm Qdrant holds this podcast and list which episode
   numbers it has. The compared set is the episodes present in **both** Qdrant
   and the local folder. If Qdrant has none, stop and report: there is no
   baseline to compare with.
3. **Run Hindsight** locally with the pinned version. Confirm retain and recall
   work on a two-sentence test.
4. **Ingest**, one document per episode: `document_id` = podcast slug plus
   episode number, a tag for the podcast, the episode date as timestamp when
   you can get it from `data/episodes.csv`. Primary run: memory bank in
   `verbatim` mode. Start with 3 episodes, measure LLM tokens, cost and time,
   project the total, and respect the ceiling.
5. **Control runs**, only if cheap: a memory bank in `chunks` mode (shows what
   the entity and date layer adds over plain storage) and a knowledge bank.
6. **Set A, ordinary questions** (the 51 rows). For each system, retrieve the
   top 5 and top 10 passages. A hit is a returned passage from the right episode
   whose text overlaps the reference context. Report hit rate at 5 and 10, mean
   reciprocal rank, and median and 95th percentile latency.
7. **Set B, cross-episode questions.** Draft 20 to 30 questions that need
   several episodes (a person's view over time, which episodes covered a topic,
   a change of opinion), each with the expected answer and the episodes that
   support it. **Give them to the owner for review before scoring**; unreviewed
   expected answers make this set worthless. Score: share of supporting
   episodes found in the top 10, then answer correctness judged by one LLM, the
   same model and prompt for both systems.
8. **Report** (see below).

## Rules for a fair comparison

- Same episodes, same questions, same number of results for both systems.
- Report how much text each system returns per question, and also score both
  under the same token budget. A system that returns more text scores higher on
  recall without being better.
- The reference contexts in set A were probably cut with the current chunking
  (about 4000 tokens). Judge hits by episode and text overlap, never by exact
  chunk match, or Qdrant wins by construction.
- 51 questions is a small set: a difference of two or three questions is noise.
  Say so in the report; do not present it as a win.
- Wait for Hindsight to finish background processing before querying. One
  outside report measured more than two minutes before new memories were
  searchable.
- The functions that decide a hit and compute the metrics get unit tests: the
  verdict depends on them. The rest of the spike code is throwaway.

## Report

Write `docs/hindsight-spike/REPORT.md` (this folder is not tracked; keep it so).

- Versions, models and settings used for both systems.
- Set A and set B tables for each system and each Hindsight mode run.
- Ingest: LLM tokens, cost and time per episode, and the projection for the full
  corpus (hundreds of episodes of 1 to 3 hours).
- Operations: what Hindsight needs to run, anything that broke, how hard a
  production deploy next to the MCP server on Fly.io looks.
- Five examples where the systems disagree most, with what each returned.
- What you could not measure or verify.
- A recommendation against this rule: switch only if Hindsight is at least as
  good on set A and clearly better on set B, at an ingest cost the owner
  accepts. Otherwise keep Qdrant.

## Limits

- `data/` holds production data. Never commit it, never paste transcript text
  into a tracked file, and keep the report and any result files untracked.
- Commit the spike code on `spike/hindsight` if useful. No push, no pull request,
  no merge to `main` (a merge to `main` deploys to production).
- No change to the Qdrant collection, the Postgres database or the bucket.
  The spike only reads from them.
- Paid calls: Hindsight ingest, Voyage, Cohere and the judge model. Keep a
  running total and stop at the ceiling.
- Stop the Hindsight container when done and say where its data volume is, so
  the owner can delete it or keep it.
