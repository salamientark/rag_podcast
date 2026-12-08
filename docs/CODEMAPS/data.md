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

Sync recognises an episode by its `guid`, else by its `audio_url` when the
stored row's guid is no longer in the feed (`sync_to_database`), and then
brings `guid`, `audio_url`, `link`, `image_url` and `audio_duration_seconds`
in line with the feed. The title is never refreshed: the audio file name is
built from it.

- Inside one feed the first item wins: an item repeating a guid, or carrying
  an audio URL that belongs to another item's row, is skipped with a warning
  and counted in `skipped`.
- Only un-prefixed direct children are read as RSS fields: `itunes:title` or
  `atom:link` never stands for `title` or `link`.
- An optional field that cannot be parsed is stored as null. A duration that
  is not finite or exceeds one week (`MAX_DURATION_SECONDS`) is null.
- `pubDate` zone names WET, WEST, BST, CET, CEST, EET and EEST are applied;
  another unknown name is read as UTC with a warning.

Access: `get_db_session()` context manager; query helpers in `database.py`
(`get_podcast_by_name_or_slug`, `get_episode_by_number`,
`get_episode_from_date`, `update_episode_in_db`, `record_episode_error`,
`clear_episode_error`, ...). `update_episode_in_db` with a `processing_stage`
also clears the three `error_*` columns.

### Migrations (`alembic/versions/`)

One baseline, `a1f0c3d2e4b5`, creating both tables in an empty database. It
replaced the six migrations of the first schema on 2026-12-08; the rows of
that schema were not carried over, the tables are filled again by the sync.
`tests/test_schema_baseline.py` runs the migration on in-memory SQLite and
checks it with Alembic's own diff against the models (types, nullability,
server defaults), compares constraint and foreign key names, and compares the
migration's Postgres DDL with the models' (what SQLite cannot show, such as
`timestamptz`). `upgrade()` raises when `episodes` or `podcasts` already
exists.

### Moving an existing database to the baseline

The baseline needs an empty database. Never `alembic stamp` the old schema: it
would mark tables that do not match the models as migrated. In this order:

1. Stop the pipeline. The MCP server cannot read the database from step 2 to
   the end of step 4: stop it too, or accept the errors.
2. Drop the old schema:
   ```sql
   DROP TABLE IF EXISTS episodes, podcasts, alembic_version CASCADE;
   DROP TYPE IF EXISTS processingstage;
   ```
3. `uv run alembic upgrade head`.
4. Full feed sync, once per podcast:
   `uv run -m src.ingestion --podcast "<name or slug>" --full-sync`.
5. Recreate the Qdrant collection (or delete its points) before the first
   embed. Every episode got a new `uuid`; Qdrant point ids and the "already
   embedded" check (`db_uuid`) are keyed on it, and nothing deletes the old
   points. Embedding on top of them stores every chunk twice and search
   returns duplicates.
6. Run the pipeline again.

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
