<!-- Generated: 2026-12-08 | Files scanned: 14 (src/db, src/storage, alembic/versions) | Token estimate: ~1300 -->

# Data

Three stores: Postgres (truth for episodes and stages), an S3-compatible
bucket (files), Qdrant (vectors).

## Postgres (`src/db/models.py`, `src/db/database.py`)

PostgreSQL only: `validate_database_url` refuses any other scheme. The URL
comes from `BACKEND_URL`. The engine is built when `src.db` is imported.

### `podcasts`

| Column        | Type    | Notes                                  |
| ------------- | ------- | -------------------------------------- |
| `id`          | int, PK | autoincrement                          |
| `name`        | string  | unique                                 |
| `slug`        | string  | unique, CLI name                       |
| `feed_url`    | string  | RSS feed                               |
| `description`, `image_url`, `language` | text/string | from the feed's channel, refreshed by every sync |

### `episodes`

| Column                      | Type         | Notes                                                    |
| --------------------------- | ------------ | -------------------------------------------------------- |
| `uuid`                      | uuid, PK     | UUID7, the only globally unique id; a `str` in Python    |
| `podcast_id`                | int, FK      | → `podcasts.id`                                          |
| `episode_id`                | int          | number inside the podcast, 1 = oldest                    |
| `guid`                      | string       | RSS item id; the audio URL when the feed gives none      |
| `title`, `description`      | string/text  | description is the whole text, markup removed            |
| `published_date`            | timestamptz  | UTC                                                      |
| `audio_url`                 | string       | RSS enclosure                                            |
| `link`, `image_url`         | string       | episode page and cover, from the feed                    |
| `audio_duration_seconds`    | int          | from `itunes:duration`                                   |
| `processing_stage`          | text + CHECK | `ProcessingStage` value, the last stage that succeeded   |
| `error_stage`, `error_message`, `error_at` | text + CHECK, text, timestamptz | the stage that failed; all null when there is no failure |
| `audio_file_path`           | string       | local path or bucket URL                                 |
| `formatted_transcript_path` | string       | local path or bucket URL                                 |
| `transcription_model`, `transcribed_at` | string, timestamptz | set when the stored transcript was produced |

Both tables carry `created_at` / `updated_at` (`TimestampMixin`, timestamptz).

- Unique: `(podcast_id, episode_id)`, `(podcast_id, guid)`.
- CHECK: `episode_id >= 1`, `audio_duration_seconds >= 0`, `error_stage` and
  `error_at` null together, stage columns hold a `ProcessingStage` value
  (lowercase: `synced`, `audio_downloaded`, `formatted_transcript`,
  `embedded`). Stages are text with a CHECK, not a Postgres enum type.
- Every datetime column is `UTCDateTime` (`models.py`): a naive datetime is
  refused on write, a read always returns an aware UTC value.
- `Episode.podcast` is a hybrid property returning the podcast **name**.

Sync recognises an episode by its `guid`, else by its `audio_url`
(`sync_to_database`), and then brings `guid`, `audio_url`, `link`,
`image_url` and `audio_duration_seconds` in line with the feed. The title is
never refreshed: the audio file name is built from it.

Access: `get_db_session()` context manager; query helpers in `database.py`
(`get_podcast_by_name_or_slug`, `get_episode_by_number`,
`get_episode_from_date`, `update_episode_in_db`, `record_episode_error`,
`clear_episode_error`, ...). `update_episode_in_db` with a `processing_stage`
also clears the three `error_*` columns.

### Migrations (`alembic/versions/`)

One baseline, `a1f0c3d2e4b5`, creating both tables in an empty database. It
replaced the six migrations of the first schema on 2026-12-08; the rows of
that schema were not carried over, the tables are filled again by the sync.
`tests/test_schema_baseline.py` runs the migration and compares the result
with the models.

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
| Embeddings  | `data/{podcast}/embeddings/episode_{n:03d}_d{dimensions}.npy`                    | —                                                                       |

`{podcast}` is the podcast name; `n` is `episode_id`.

Storage classes (`src/storage/`): `BaseStorage` (abstract: `file_exist`,
`save_file`, `create_episode_workspace`, `_get_absolute_filename`),
`LocalStorage`, `CloudStorage` (boto3, any S3-compatible provider; also
`object_url`, `key_from_url`, `object_exists`). `get_cloud_storage()` returns one
cached `CloudStorage` (`lru_cache`): the `BUCKET_*` variables are read on the
first call.

A path column may hold a local path or a bucket URL. Code that needs the file
on disk goes through `resolve_local_transcript`, never opens the column value
directly.
