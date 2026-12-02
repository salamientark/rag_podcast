"""Tests for the deterministic Qdrant point ids."""

import uuid

import pytest

from src.db.point_ids import episode_point_id

EPISODE = "0190a0c0-0000-7000-8000-000000000001"
OTHER_EPISODE = "0190a0c0-0000-7000-8000-000000000002"


def test_same_chunk_always_gets_the_same_id() -> None:
    assert episode_point_id(EPISODE, 3) == episode_point_id(EPISODE, 3)


def test_id_is_a_valid_uuid() -> None:
    assert str(uuid.UUID(episode_point_id(EPISODE, 0))) == episode_point_id(EPISODE, 0)


def test_chunks_of_one_episode_get_different_ids() -> None:
    ids = {episode_point_id(EPISODE, index) for index in range(50)}

    assert len(ids) == 50


def test_same_chunk_index_of_two_episodes_get_different_ids() -> None:
    assert episode_point_id(EPISODE, 0) != episode_point_id(OTHER_EPISODE, 0)


def test_id_is_stable_across_releases() -> None:
    # Pinned on purpose: a different value means the namespace changed, and
    # every point already in Qdrant would be duplicated on the next upload.
    assert episode_point_id(EPISODE, 0) == str(
        uuid.uuid5(uuid.UUID("6f3a1c52-9d0e-4b7a-8a1f-2c5d7e9b0a41"), f"{EPISODE}:0")
    )


def test_empty_episode_uuid_is_refused() -> None:
    with pytest.raises(ValueError, match="db_uuid is required"):
        episode_point_id("", 0)


def test_negative_chunk_index_is_refused() -> None:
    with pytest.raises(ValueError, match="chunk_index must be 0 or more"):
        episode_point_id(EPISODE, -1)
