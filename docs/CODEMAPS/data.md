<!-- Generated: 2026-12-01 | Files scanned: 11 (src/db, src/storage, alembic/versions) | Token estimate: ~1000 -->

# Data

Three stores: Postgres (truth for episodes and stages), an S3-compatible
bucket (files), Qdrant (vectors). Contracts: `src/CLAUDE.md` § "Contracts /
Invariants", `src/db/CLAUDE.md`, `src/storage/CLAUDE.md`.

## Postgres (`src/db/models.py`, `src/db/database.py`)

PostgreSQL only: `validate_database_url` refuses any other scheme. The URL
comes from `BACKEND_URL`. The engine is built when `src.db` is imported.

### `podcasts`

| Column     | Type    | Notes            |
| ---------- | ------- | ---------------- |
| `id`       | int, PK | autoincrement    |
| `name`     | string  | unique           |
| `slug`     | string  | unique, CLI name |
| `feed_url` | string  | RSS feed         |

### `episodes`

| Column                      | Type        | Notes                                              |
| --------------------------- | ----------- | -------------------------------------------------- |
| `uuid`                      | string, PK  | UUID7, the only globally unique id                 |
| `podcast_id`                | int, FK     | → `podcasts.id`                                    |
| `episode_id`                | int         | number inside the podcast, 1 = oldest              |
| `title`, `description`      | string/text |                                                    |
| `published_date`            | datetime    |                                                    |
| `audio_url`                 | string      | how the RSS sync recognises an episode             |
| `processing_stage`          | enum        | `ProcessingStage`, default `SYNCED`                |
| `audio_file_path`           | string      | local path or bucket URL                           |
| `formatted_transcript_path` | string      | local path or bucket URL                           |
| `summary_path`              | text        | bucket URL                                         |
| `raw_transcript_path`, `speaker_mapping_path` | string | legacy, unused by the current pipeline |
| `transcript_duration`, `transcript_confidence` | int, float |                                    |

Both tables carry `created_at` / `updated_at` (`TimestampMixin`).

Unique constraints: `(podcast_id, episode_id)`, `(podcast_id, audio_url)`.
`Episode.podcast` is a hybrid property returning the podcast **name**.

Access: `get_db_session()` context manager; query helpers in `database.py`
(`get_podcast_by_name_or_slug`, `get_episode_by_number`,
`get_episode_from_date`, `update_episode_in_db`, ...).

### Migrations (`alembic/versions/`, oldest first)

`90dfcd298097` init · `3975fa47cd25` summary field · `f981d91c9652` summary →
`summary_path` · `8144ce02b58c` `ERROR` enum value · `0e6cd81255d8` `podcasts`
table + FK · `c41d7a9e2b10` unique episode number per podcast.

## Qdrant (`src/db/qdrant_client.py`, `src/db/point_ids.py`)

One collection (`QDRANT_COLLECTION_NAME`), 1024 dimensions, cosine distance.
One point per transcript chunk.

- **Point id**: `episode_point_id(db_uuid, chunk_index)`, a UUID5. Same chunk,
  same id: an upload is an overwrite, never a duplicate.
- **Payload**: `podcast`, `episode_id`, `title`, `db_uuid`, `dimensions`,
  `publication_date` (ISO 8601, UTC), `chunk_index`, `total_chunks`,
  `token_count`, `text`.
- **Payload indexes** (`ensure_payload_indexes`): `podcast` KEYWORD,
  `episode_id` INTEGER, `db_uuid` KEYWORD.
- Link back to SQL: payload `db_uuid` == `Episode.uuid`.

## Files

| What        | Local (`data/`, gitignored)                                                      | Bucket key                                                              |
| ----------- | -------------------------------------------------------------------------------- | ----------------------------------------------------------------------- |
| Audio       | `data/{podcast}/audio/episode_{n:03d}_{title}.mp3`                               | `{podcast}/audio/…`                                                     |
| Transcript  | `data/{podcast}/transcripts/episode_{n:03d}/formatted_episode_{n:03d}.txt`       | `{podcast}/transcripts/episode_{n:03d}/formatted_episode_{n:03d}.txt`   |
| Summary     | —                                                                                | `{podcast}/summaries/episode_{n:03d}_summary.txt`                       |
| Embeddings  | `data/{podcast}/embeddings/episode_{n:03d}_d{dimensions}.npy`                    | —                                                                       |

`{podcast}` is the podcast name; `n` is `episode_id`.

Storage classes (`src/storage/`): `BaseStorage` (abstract: `file_exist`,
`save_file`, `create_episode_workspace`, `_get_absolute_filename`),
`LocalStorage`, `CloudStorage` (boto3, any S3-compatible provider; also
`object_url`, `key_from_url`, `object_exists`). `get_cloud_storage()` builds a
new `CloudStorage` (and reads the `BUCKET_*` variables) on every call.

A path column may hold a local path or a bucket URL. Code that needs the file
on disk goes through `resolve_local_transcript`, never opens the column value
directly.
