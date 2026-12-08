# rag_podcast

Turns podcast episodes into searchable, citable transcripts and serves them to readers and to language-model clients.

## Language

**Episode number**:
The position of an episode within one podcast, as its publisher numbers it.
_Avoid_: Episode id, episode index

## Relationships

- An **Episode number** identifies an episode only together with its podcast; two podcasts can both have an episode 12

## Flagged ambiguities

- "episode id" was used to mean both the per-podcast **Episode number** and the globally unique identifier of an episode — resolved: "id" is never used for the per-podcast number.
