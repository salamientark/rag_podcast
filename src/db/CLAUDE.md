# Database Module (src/db)

## Overview

This module provides dual-database support for the podcast RAG system:

- **PostgreSQL** (via SQLAlchemy, migrations with Alembic): Stores podcasts, episode metadata and processing state
- **Qdrant**: Vector database for semantic search over episode embeddings

The module uses context managers for safe, session-per-operation database access with comprehensive logging and error handling.

## Key Components

### models.py

**Episode Model**

- Primary table storing podcast episode metadata and processing state
- Primary key is `uuid` (string UUID7)
- Tracks processing pipeline through `ProcessingStage` enum
- `episode_id` is a per-podcast sequential integer (NOT globally unique)

**ProcessingStage Enum**

- Sequential processing stages: `SYNCED → AUDIO_DOWNLOADED → RAW_TRANSCRIPT → FORMATTED_TRANSCRIPT → EMBEDDED`
- Each stage implies all previous stages are complete
- Used by reconciliation logic to determine status from filesystem

**TimestampMixin**

- Adds automatic `created_at` and `updated_at` timestamps
- Uses database-level defaults (`func.now()`) for consistency

### database.py

**Core Functions**

- `get_db_session()`: Context manager for session-per-operation pattern
- `init_database()`: Creates all tables (not migrations)
- `update_episode_in_db()`: Updates episode by UUID (only updates non-None fields)
- `get_podcasts()`: Returns list of unique podcast names
- `get_episode_by_number(podcast_name, episode_number)`: One episode by its number inside a podcast

**PostgreSQL connection settings**

- `QueuePool` connection pooling (`pool_size=10`)
- Per-connection `SET`s applied on connect (`optimize_postgresql_connection`): 30 s statement timeout, 10 s lock timeout, 60 s idle-in-transaction timeout, TCP keepalives
- PostgreSQL only: `validate_database_url` refuses any other scheme

### qdrant_client.py

**Core Functions**

- `get_qdrant_client()`: Context manager for Qdrant connections
- `create_collection()`: Creates collection if not exists
- `insert_one_point()`: Inserts single vector. Pass `point_id=episode_point_id(db_uuid, chunk_index)` (`point_ids.py`) for episode chunks so a second upload overwrites the first; a random id is used otherwise
- `check_episode_exists_in_qdrant()`: Checks if episode is already embedded (by `episode_id`)
- `get_episode_vectors()`: Retrieves all vectors for an episode (by `db_uuid`, supports multi-chunk)
- `ensure_payload_indexes()`: Creates indexes for `episode_id` and `db_uuid` fields

## Critical Contracts (for reviews)

### Episode identity

- SQL primary key: `Episode.uuid` (string)
- Per-podcast integer: `Episode.episode_id`
- Do not query `Episode.id` (does not exist)

### Qdrant payload schema

To support filtering and retrieval, Qdrant payloads must include:

- `db_uuid` (string) — MUST match `Episode.uuid`
- `episode_id` (int)
- `podcast` (string)
- `title` (string)
- For chunked embeddings: `chunk_index`, `total_chunks`
- For RAG: `text` (string)

### Qdrant payload indexes

Before filtering/scrolling by payload fields, ensure indexes exist:

- `episode_id`: INTEGER
- `db_uuid`: KEYWORD

Filtering without indexes can be slow or fail.

## Important Patterns

### Session-Per-Operation

```python
# PostgreSQL
with get_db_session() as session:
    episode = session.query(Episode).filter_by(uuid=uuid).first()
    episode.processing_stage = ProcessingStage.EMBEDDED
    session.commit()

# Qdrant
with get_qdrant_client() as client:
    client.upsert(collection_name="...", points=[...])
```

### Selective Updates

```python
# Only updates non-None fields
update_episode_in_db(
    uuid="abc-123",
    processing_stage=ProcessingStage.AUDIO_DOWNLOADED,
    audio_file_path="/path/to/audio.mp3"
)
```

### Multi-Chunk Episodes

- Episodes can have multiple embeddings (chunks)
- Vectors stored with `chunk_index` in payload
- `get_episode_vectors()` retrieves all chunks sorted by index
- Legacy single-chunk episodes supported (chunk_index defaults to 0)

## Environment Variables

Required in `.env`:

```bash
BACKEND_URL=postgresql://user:password@host:5432/dbname
QDRANT_URL=http://localhost:6333
QDRANT_COLLECTION_NAME=podcast_episodes
QDRANT_API_KEY=xxx  # Optional for local deployment
```

## Gotchas

1. **Episode IDs vs UUIDs**: `episode_id` is NOT unique across podcasts. Always use `uuid` for cross-podcast lookups and Qdrant linking.
2. **Processing Stage Transitions**: Stages are sequential and implied - don't skip stages, reconciliation logic depends on this order.
3. **Engine at import**: `database.py` reads `BACKEND_URL` and builds the engine when `src.db` is imported, and raises if the variable is unset. Tests set a placeholder URL in `tests/conftest.py`; the engine only connects on first use.
4. **Qdrant Payload Indexes**: Must call `ensure_payload_indexes()` before filtering on `episode_id` or `db_uuid`.
5. **Database Migrations**: `init_database()` creates tables but doesn't run Alembic migrations - use `alembic upgrade head`.
6. **Multi-Chunk Limit**: `get_episode_vectors()` assumes max 100 chunks per episode. Increase `limit` parameter if episodes exceed this.
