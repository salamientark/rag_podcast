"""Tests for the database-driven podcast lookup used by the MCP tools."""

import pytest
from sqlalchemy.exc import OperationalError

from src.mcp import podcast_lookup
from src.mcp.podcast_lookup import resolve_podcast

PODCASTS = [("New Feed", "new-feed"), ("Show A", "show-a")]


@pytest.fixture
def fake_database(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace the database read with an in-memory podcast table."""
    monkeypatch.setattr(podcast_lookup, "load_podcasts", lambda: PODCASTS)


@pytest.mark.parametrize("typed", ["Show A", "show a", "  SHOW-A  "])
def test_name_or_slug_resolves_to_canonical_name(fake_database, typed: str) -> None:
    assert resolve_podcast(typed).name == "Show A"


def test_podcast_added_later_needs_no_code_change(fake_database) -> None:
    assert resolve_podcast("new-feed").name == "New Feed"


@pytest.mark.parametrize("typed", ["Unknown Show", "", None])
def test_unknown_podcast_lists_what_is_available(fake_database, typed) -> None:
    lookup = resolve_podcast(typed)
    assert lookup.name is None
    assert "New Feed | Show A" in lookup.error


def test_database_outage_is_not_reported_as_unknown_podcast(monkeypatch) -> None:
    def down() -> list[tuple[str, str]]:
        raise OperationalError("SELECT", {}, Exception("connection refused"))

    monkeypatch.setattr(podcast_lookup, "load_podcasts", down)
    with pytest.raises(OperationalError):
        resolve_podcast("Show A")
