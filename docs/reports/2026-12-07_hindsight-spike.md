# Hindsight spike: report

Links: specs/2026-12-04_hindsight-spike.md, adr/2026-12-07_hindsight-over-qdrant.md

Written 2026-12-07. Answers the spec linked above. The owner decided against
this report's recommendation the same day: see the ADR linked above.

Filed here on 2026-12-08. The body is unchanged and names the paths of the day
it was written: `docs/hindsight-spike/results/` is now
`docs/reports/2026-12-07_hindsight-spike/` (not tracked, holds transcript text).

## Recommendation

**Keep Qdrant. Do not switch to Hindsight.**

The rule was: switch only if Hindsight is at least as good on ordinary questions
(set A) and clearly better on cross-episode questions (set B), at an acceptable
ingest cost.

- Set A: Hindsight finds the right passage in the top 10 as often as Qdrant, but
  ranks it lower (hit at 5: 72% against 91%).
- Set B: Hindsight is not clearly better. Its best mode ties Qdrant on answer
  support (74% against 78%) and is slightly behind on episode coverage.
- Ingest cost is small (about $0.03 to $0.05 per episode), so cost is not the
  obstacle.
- A memory-bank query took about 54 seconds on this machine. That alone rules
  it out for the MCP server without a GPU or a hosted reranker.
- The part of Hindsight that costs money, LLM extraction of entities and dates,
  changed nothing measurable: the `verbatim` bank and the no-LLM `chunks` bank
  scored the same everywhere.

**The useful finding is about Qdrant, not Hindsight.** Hindsight reached the
same answer support as Qdrant with about a third of the text (7,000 tokens
against 20,000 per question). The cause is passage size: Qdrant chunks are
about 4,000 tokens, Hindsight's are about 3,000 characters. Smaller chunks in
the existing stack would probably give the same gain. That was not tested here
and is the follow-up worth doing.

This verdict rests on 5 episodes, 43 and 26 questions, and a set B that no
person reviewed. It is enough to say "no reason to switch". It is not enough to
rank the two systems precisely.

## What was compared

| | Qdrant baseline | Hindsight |
| --- | --- | --- |
| Version | Qdrant Cloud 1.20.2, collection `rag_podcast` (production, read only) | `ghcr.io/vectorize-io/hindsight:1.3.1`, local Docker |
| Embeddings | `voyage-3.5` | `BAAI/bge-m3`, local CPU (memory banks); `google/embeddinggemma-2`, local CPU (knowledge bank) |
| Reranker | Cohere `rerank-v3.5` | `hindsight-ai/hs-rerank-1`, local CPU (memory banks); none (knowledge bank) |
| Keyword search | none | PostgreSQL full text, French dictionary |
| LLM at ingest | none | `gemini-3.1-flash-lite`, `verbatim` mode only |
| Passage size | about 4,000 tokens (14,000 characters) | 3,000 characters (memory banks), about 1,700 characters (knowledge bank) |
| Retrieval | 20 candidates, reranked to 10 (production: 10 to 5) | recall with a 32,768-token budget, first 10 kept; Hindsight has no top-k |

Hindsight modes run: memory bank `verbatim` (primary), memory bank `chunks`
(no LLM), knowledge bank. The default English-only embedder was replaced by
bge-m3, as the Hindsight docs advise for French. Observations were off.

Episodes: 461, 462, 464, 468, 469 of Le rendez-vous Jeux, the five that carry
the most set A questions. Both systems searched only these five. Qdrant holds
71 episodes of this podcast, the same 71 that have a local transcript, and a
spot check on four episodes showed its chunks are exact substrings of the local
files.

The handoff expected the local Qdrant container to hold the baseline. It is
empty; `.env` points to Qdrant Cloud, which is what was read.

## Set A: ordinary questions

43 of the 51 questions have all their reference text inside the five episodes.
Two of the 51 (ids 34 and 35) cite text found in no local episode and are
unusable. A hit is a passage from a reference episode sharing at least 40% of
the shorter text's word 4-grams with a reference context.

Top 10 as returned:

| System | Hit at 5 | Hit at 10 | MRR | Latency p50 / p95 | Tokens returned |
| --- | --- | --- | --- | --- | --- |
| Qdrant | 90.7% | 93.0% | 0.758 | 4.8 s / 21 s | 39,000 |
| Hindsight verbatim | 72.1% | 90.7% | 0.580 | 54 s / 65 s | 6,400 |
| Hindsight chunks | 72.1% | 88.4% | 0.602 | 53 s / 57 s | 6,400 |
| Hindsight knowledge bank | 74.4% | 86.0% | 0.538 | 0.18 s / 0.22 s | 4,500 |

Hit at 10 under an equal token budget:

| System | 4,000 tokens | 8,000 tokens |
| --- | --- | --- |
| Qdrant | 62.8% | 83.7% |
| Hindsight verbatim | 76.7% | 90.7% |
| Hindsight chunks | 76.7% | 88.4% |
| Hindsight knowledge bank | 86.0% | 86.0% |

How to read it:

- **Hit at 10 is a tie.** The systems differ by one to three questions out of
  43, which is noise. The five episodes are only 49 Qdrant chunks, so a top 10
  returns a fifth of the corpus and almost cannot miss.
- **Qdrant ranks better.** At hit at 5 it wins 11 questions and loses 3 against
  each memory-bank mode (sign test p = 0.057). That is borderline, but the same
  gap appears in all three Hindsight modes. Part of it is size: a 4,000-token
  chunk overlaps the reference more easily than a 3,000-character passage. In
  several misses Hindsight returned ten passages from the correct episode and
  none overlapped the reference.
- **Under an equal budget the order flips**, because one Qdrant chunk uses the
  whole 4,000-token budget. Only the knowledge bank against Qdrant at 4,000
  tokens passes a significance test (13 to 3, p = 0.02).
- The hit rule is stable: results do not change between thresholds 0.2 and 0.5.
- Production's temporal sort fired on one question in this subset (id 42). It
  does not change any conclusion.

## Set B: cross-episode questions

26 questions in French, each needing two to four of the five episodes.

**Status: machine-verified, not owner-reviewed.** One agent drafted 27
questions; a second, independent agent checked every one against the
transcripts, kept 14, corrected 12 and dropped 1. The handoff says an unreviewed
set B is worthless. This one is better than unreviewed and weaker than reviewed:
nobody confirmed these are questions a listener would ask. Audit trail:
`results/set_b_audit.md`.

Share of supporting episodes found:

| System | Top 5 | Top 10 | All found in top 10 |
| --- | --- | --- | --- |
| Qdrant | 82.7% | 97.4% | 24 of 26 |
| Hindsight verbatim | 73.1% | 91.7% | 21 of 26 |
| Hindsight chunks | 73.1% | 91.7% | 21 of 26 |
| Hindsight knowledge bank | 70.5% | 76.9% | 11 of 26 |

Qdrant against verbatim at top 10: 4 wins, 1 loss, 21 ties (noise). Qdrant
against the knowledge bank: 13 wins, 0 losses (real).

Answer support: each expected answer was split into claims, and a judge decided
which claims the returned passages state. Same claims, same prompt and same
judge model for every row.

| System and output | Tokens per question | Claims supported | Fully supported |
| --- | --- | --- | --- |
| Qdrant, top 5 chunks (what production returns) | 19,700 | 78.4% | 7 of 26 |
| Hindsight verbatim, all 10 passages | 7,000 | 74.3% | 12 of 26 |
| Hindsight knowledge bank, all 10 passages | 4,700 | 53.5% | 2 of 26 |
| Qdrant cut to 8,000 tokens (2 chunks) | 8,000 | 54.6% | 1 of 26 |

- Qdrant top 5 against Hindsight verbatim: 7 wins, 7 losses, 12 ties. **A tie.**
- At an equal 8,000 tokens, Hindsight verbatim wins 16 and loses 3 (p = 0.004).
  This is the chunk-size effect again: 8,000 tokens is two Qdrant chunks, which
  rarely span three episodes.
- The knowledge bank is clearly worse on cross-episode questions: it tends to
  return passages from two episodes only.

The judge was Claude Sonnet run as blinded subagents (system names hidden,
items shuffled), not a pinned API model. The planned Gemini judge failed: one
model allows 20 requests a day on the free tier, the other stalled on 503
errors. A partial Gemini run exists (`results/judge_*_verified.jsonl`) and is
not used in the tables.

## Ingest

Measured on 5 episodes, 42 KB to 167 KB each.

| Mode | LLM calls per episode | Tokens in / out | Cost (list price) | Time |
| --- | --- | --- | --- | --- |
| `verbatim` | 36 to 68 | 67k to 132k / 6k to 14k | $0.026 to $0.050 | 4 to 5.5 min |
| `chunks` | 0 | 0 | $0 | 1 to 3.5 min |
| Knowledge bank | 0 | 0 | $0 | 3 to 14 min |

Verbatim figures are the three clean runs (one LLM call at a time). Input
tokens are two to three times the transcript size because each chunk carries the
extraction prompt. Times are on a laptop CPU.

Projection for `verbatim`, at about $0.03 per 100 KB of transcript:

| Corpus | Cost at list price | Time, one call at a time |
| --- | --- | --- |
| 71 compared episodes | about $2 to $4 | about 6 hours |
| 500 episodes of 1 to 3 hours | about $15 to $30 | about 40 hours |

A paid Gemini key removes the one-call-at-a-time limit; local embedding (the
`chunks` time) is then the floor, about 20 hours for 500 episodes on this CPU.

Money actually billed: **$0**. The Gemini key is on the free tier and the Cohere
key is a trial key. At list prices the spike used about $0.60 of Gemini (ingest
$0.26 including failed and retried runs, setup tests $0.04, partial judge run
about $0.30), about 100 Cohere rerank calls and a negligible amount of Voyage.

## Operations

What Hindsight needs: one container (API, worker, PostgreSQL inside), a 4.5 GB
image, a 4.2 GB model volume, an LLM key. Fine for a workstation.

What broke or surprised:

- **Query latency.** About 54 s per memory-bank query: the local cross-encoder
  reranks 3,000-character chunks on CPU. The knowledge bank, with no reranker,
  answers in 0.2 s but retrieves worse.
- **Rate limits fail whole episodes.** With the default concurrency the Gemini
  free tier (15 requests a minute) returned 429s; after four retries Hindsight
  failed the whole episode (464), with no partial resume. Setting
  `HINDSIGHT_API_RETAIN_LLM_MAX_CONCURRENT=1` fixed it.
- **Model download.** The bge-m3 download inside the container stalled twice
  and startup timed out; the weights were fetched by hand into the volume.
- **No top-k.** Recall takes a token budget only; the caller trims.
- **Stale stats.** `GET /banks/{bank}/stats` is cached; waiting for processing
  must use the operations list.

Deploying next to the MCP server on Fly.io looks hard. The memory bank needs a
GPU machine or a hosted reranker to answer in reasonable time, plus a persistent
volume for PostgreSQL and models, against today's stateless server that calls
three hosted APIs. Hindsight also releases weekly and its API moves.

Two things found on the way that concern production, not Hindsight:

- `COHERE_API_KEY` in `.env` is a **trial key limited to 10 calls a minute**.
  If Fly uses the same key, the MCP server fails under modest load.
- The transcript of episode 468 contains its middle block three times, and
  speaker labels in 461, 462 and 464 are often wrong. Both hurt any retrieval
  system.

## Five questions where the systems disagree most (set A)

Rank of the first hit; "none" means no hit in the top 10.

| Id | Topic | Qdrant | Verbatim | Knowledge bank | What happened |
| --- | --- | --- | --- | --- | --- |
| 33 | Layoffs against growth in releases (461, 469) | 1 | none | 7 | Hindsight returned ten passages, all from 469, none overlapping; Qdrant mixed 469 and 461 |
| 23 | Uses of AI in games (461, 464) | 1 | none | none | Hindsight passages came from the right two episodes but not the reference text |
| 15 | Ubisoft discussion (468) | 1 | none | 4 | All ten verbatim passages from 468, none overlapping; the repeated block in 468 fills the list |
| 0 | Format of the premium episode (469) | none | 1 | 4 | Qdrant never returned a 469 chunk; Hindsight ranked the right passage first |
| 40 | Donkey Kong Bananza and Nintendo (468) | 1 | 9 | none | Hindsight ranked passages from four other episodes first |

Pattern: Hindsight usually reaches the right episode and misses the reference
span; Qdrant's large chunks cover it. Question 0 shows the reverse case, where a
small, specific passage wins.

## Not measured or not verified

- **More than five episodes.** With 49 chunks in play, top-10 metrics saturate.
  Ranking differences would matter more over 71 episodes or the full corpus.
- **The time layer.** Only episode 461 has a date in `episodes.csv`; the other
  four went in undated. Hindsight's date handling was effectively not tested.
- **Observations and `concise` mode.** Not run. They are where a graph or fact
  layer would show an advantage on cross-episode questions, at higher cost.
- **Language.** Set A questions are in English, set B in French, transcripts in
  French. Hindsight's keyword arm cannot match across languages. The two sets
  are therefore not comparable with each other.
- **Latency.** Qdrant numbers include a flaky network and trial-key throttling;
  Hindsight numbers are a laptop CPU. Neither predicts production.
- **Qdrant with smaller chunks.** The obvious control for the main finding.
- **The hit rule on rewritten text.** It measures word overlap. It was only
  used on verbatim text here, where it is safe.
- **Judge quality.** No human checked the judge's verdicts. The 26 claim lists
  came from two Gemini models (23 and 3).
- **Hindsight Cloud and vendor benchmarks.** Not used, not checked.
- Whether the Cohere trial key is the one in production.

## Suggested next step

Test smaller chunks in the existing stack: re-chunk the same five episodes at
about 800 to 1,000 tokens into a scratch Qdrant collection, and rerun both sets
with the scripts from this spike. If answer support holds at a third of the
tokens, that is a cheaper win than any change of system.

## Where things are

- Code: branch `spike/hindsight`, worktree `.claude/worktrees/hindsight-spike`,
  folder `scripts/hindsight_spike/` (notes in `HINDSIGHT_NOTES.md`), tests in
  `tests/test_hindsight_spike_*.py` (105 tests). Not pushed.
- Results: `docs/hindsight-spike/results/` (untracked; holds transcript text).
- Hindsight container `rag-podcast-hindsight`: **stopped**. Volumes kept:
  `rag-podcast-hindsight-data` (191 MB, the three banks) and
  `rag-podcast-hindsight-models` (4.2 GB). To delete everything:
  `docker rm rag-podcast-hindsight && docker volume rm rag-podcast-hindsight-data rag-podcast-hindsight-models`.
- An older stopped container `hindsight-spike` and volume
  `memory_spike_hindsight-data` were already on the machine and were not touched.
