"""Tests for the names built from episode and podcast titles."""

import pytest

from src.ingestion.audio_scrap import generate_filename, sanitize_filename
from src.ingestion.sync_episodes import generate_slug


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Hello World", "hello_world"),
        ("  Spaces   everywhere  ", "spaces_everywhere"),
        ("C'est l'été: épisode #42!", "cest_lt_pisode_42"),
        ("", "unknown_episode"),
        ("!!!", "unknown_episode"),
    ],
)
def test_sanitize_filename(title: str, expected: str) -> None:
    assert sanitize_filename(title) == expected


def test_sanitize_filename_cuts_at_a_word_boundary() -> None:
    title = "un deux trois quatre cinq"

    assert sanitize_filename(title, max_length=12) == "un_deux"


def test_generate_filename_pads_the_episode_number() -> None:
    assert generate_filename(7, "Hello World") == "episode_007_hello_world.mp3"


def test_generate_filename_keeps_numbers_above_999() -> None:
    assert generate_filename(1234, "Hello") == "episode_1234_hello.mp3"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Le rendez-vous Tech", "le-rendez-vous-tech"),
        ("  Show A!  ", "show-a"),
        ("Tech & Co", "tech-co"),
        ("", "untitled-podcast"),
        ("???", "untitled-podcast"),
    ],
)
def test_generate_slug(name: str, expected: str) -> None:
    assert generate_slug(name) == expected
