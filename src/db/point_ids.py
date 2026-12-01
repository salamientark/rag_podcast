"""Deterministic Qdrant point ids for episode chunks.

A point id derived from the episode and the chunk position makes uploads
idempotent: sending the same chunk twice overwrites the point instead of
adding a duplicate that would show up twice in search results.
"""

import uuid

# Fixed namespace: changing it changes every id, so existing points would be
# duplicated on the next upload instead of overwritten.
_POINT_NAMESPACE = uuid.UUID("6f3a1c52-9d0e-4b7a-8a1f-2c5d7e9b0a41")


def episode_point_id(db_uuid: str, chunk_index: int) -> str:
    """Build the Qdrant point id of one chunk of one episode.

    Args:
        db_uuid: The episode's `Episode.uuid`.
        chunk_index: Position of the chunk inside the episode, starting at 0.

    Returns:
        A UUID string that is always the same for the same episode and chunk.

    Raises:
        ValueError: If `db_uuid` is empty or `chunk_index` is negative.
    """
    if not db_uuid:
        raise ValueError("db_uuid is required to build a point id")
    if chunk_index < 0:
        raise ValueError(f"chunk_index must be 0 or more, got {chunk_index}")
    return str(uuid.uuid5(_POINT_NAMESPACE, f"{db_uuid}:{chunk_index}"))
