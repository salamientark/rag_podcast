# Hindsight replaces Qdrant for podcast search

Status: accepted
Links: reports/2026-12-07_hindsight-spike.md, specs/2026-12-07_hindsight-migration.md

Podcast search moves from Qdrant (with Voyage embeddings and Cohere reranking)
to Hindsight, for every podcast, in the offline pipeline and in the MCP server.
The owner decided this on 2026-12-07, against the recommendation of the spike
report, which was to keep Qdrant.

## Why, against the report

The spike ran Hindsight with local models on CPU (`BAAI/bge-m3` embeddings,
the `hs-rerank-1` reranker), against Qdrant's hosted `voyage-3.5` and Cohere
`rerank-v3.5`. In that setup Hindsight tied Qdrant on cross-episode answer
support (74.3% against 78.4%, a 7-7 tie by question) while returning about a
third of the text (7k tokens against 20k). It was behind on single-episode
questions (hit at 5: 72.1% against 90.7%, p = 0.057) and slightly behind on
episode coverage (91.7% against 97.4%). The owner's judgement is that the local
models were a handicap, that with the same models as Qdrant Hindsight should do
better, and that a higher running cost is acceptable for that.

This is a bet, not a measured result: Hindsight with the hosted models was
never run. The migration spec makes proving it the second step, before any data
is migrated, and the decision stays with the owner if the numbers disagree.

## Considered options

- **Keep Qdrant and re-chunk to 800-1,000 tokens** (the report's
  recommendation). Cheaper, and it addresses the report's main finding, that
  Qdrant's chunks of about 4,000 tokens inflate the text returned. Not chosen:
  it leaves retrieval on fixed chunks.
- **Hindsight knowledge bank.** Fast (0.18 s median) but clearly worse on
  cross-episode questions (53.5% answer support). Not chosen.

## Consequences

- Hindsight is stateful and does not fit the current Fly machine (1 shared CPU,
  512 MB). Production hosting is a new cost and an open choice.
- The 54 s median query time measured in the spike came from the local reranker
  on CPU. It must be solved before the MCP server depends on Hindsight.
- Qdrant stays untouched and readable until the owner confirms the cutover, and
  the cutover sits behind a setting. Removing Qdrant is a later, separate change.
