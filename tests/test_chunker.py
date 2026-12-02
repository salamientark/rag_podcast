"""Tests for token counting, truncation, chunking and the Voyage limit check."""

from types import SimpleNamespace

import pytest

from src.chunker.chunker import chunk_long_text, chunks_to_text
from src.chunker.token_counter import (
    VOYAGE_LIMITS,
    check_voyage_limits,
    count_tokens,
    truncate_to_tokens,
)

LONG_TEXT = "Bonjour à tous et bienvenue dans ce nouvel épisode. " * 200


def test_count_tokens_of_empty_text_is_zero() -> None:
    assert count_tokens("") == 0


def test_count_tokens_grows_with_the_text() -> None:
    assert count_tokens("bonjour le monde") < count_tokens("bonjour le monde " * 10)


def test_count_tokens_rejects_unknown_encoding() -> None:
    with pytest.raises(ValueError, match="Invalid encoding name"):
        count_tokens("bonjour", encoding_name="not-an-encoding")


def test_truncate_keeps_short_text_unchanged() -> None:
    assert truncate_to_tokens("bonjour", max_tokens=50) == "bonjour"


def test_truncate_cuts_long_text_to_the_limit() -> None:
    truncated = truncate_to_tokens(LONG_TEXT, max_tokens=20)

    assert count_tokens(truncated) <= 20
    assert LONG_TEXT.startswith(truncated)


def test_text_under_the_limit_is_one_chunk() -> None:
    assert chunk_long_text("bonjour", max_tokens=100) == ["bonjour"]


def test_long_text_is_split_into_chunks_within_the_limit() -> None:
    chunks = chunk_long_text(LONG_TEXT, max_tokens=100, overlap_percent=0.1)

    assert len(chunks) > 1
    assert all(count_tokens(chunk) <= 100 for chunk in chunks)


def test_consecutive_chunks_overlap() -> None:
    without_overlap = chunk_long_text(LONG_TEXT, max_tokens=100, overlap_percent=0.0)
    with_overlap = chunk_long_text(LONG_TEXT, max_tokens=100, overlap_percent=0.5)

    assert len(with_overlap) > len(without_overlap)


def test_chunks_to_text_strips_whitespace() -> None:
    chunks = [SimpleNamespace(text="  un  "), SimpleNamespace(text="deux\n")]

    assert chunks_to_text(chunks) == ["un", "deux"]


def test_voyage_limits_accept_a_small_text() -> None:
    result = check_voyage_limits("bonjour", model="voyage-3.5")

    assert result["fits"] is True
    assert result["num_texts"] == 1
    assert result["issues"] == []
    assert result["model_limits"] == VOYAGE_LIMITS["voyage-3.5"]


def test_voyage_limits_reject_unknown_model() -> None:
    with pytest.raises(ValueError, match="Unknown Voyage AI model"):
        check_voyage_limits("bonjour", model="voyage-0")


def test_voyage_limits_report_too_many_texts() -> None:
    too_many = ["a"] * (VOYAGE_LIMITS["voyage-3.5"]["batch_size"] + 1)

    result = check_voyage_limits(too_many, model="voyage-3.5")

    assert result["fits"] is False
    assert any("batch size" in issue for issue in result["issues"])


def test_voyage_limits_report_a_text_longer_than_the_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tiny = {"context_length": 5, "batch_total": 1000, "batch_size": 10}
    monkeypatch.setitem(VOYAGE_LIMITS, "voyage-3.5", tiny)

    result = check_voyage_limits(LONG_TEXT, model="voyage-3.5")

    assert result["fits"] is False
    assert any("context length" in issue for issue in result["issues"])
