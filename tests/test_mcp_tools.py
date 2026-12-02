"""Tests for the MCP tools: what a client gets back, with the stores stubbed.

`@mcp.tool()` turns each function into a FastMCP tool object; the function
itself is its `.fn`.
"""

import asyncio
import io
import json
from importlib import import_module
from types import SimpleNamespace
from typing import Any

import pytest
from botocore.exceptions import ClientError
from fastmcp import Client
from fastmcp.exceptions import ToolError
from sqlalchemy.exc import OperationalError

from src.mcp import config, podcast_lookup

ask_module = import_module("src.mcp.tools.ask_podcast")
info_module = import_module("src.mcp.tools.get_episode_info")
summary_module = import_module("src.mcp.tools.get_episode_summary")
episodes_module = import_module("src.mcp.tools.list_episodes")
podcasts_module = import_module("src.mcp.tools.list_podcasts")

ask_podcast = ask_module.ask_podcast.fn
get_episode_info = info_module.get_episode_info.fn
get_episode_summary = summary_module.get_episode_summary.fn
list_episodes = episodes_module.list_episodes.fn
list_podcasts = podcasts_module.list_podcasts.fn

SUMMARY_URL = "https://bucket.example/Show A/summaries/episode_001_summary.txt"


def _episode(number: int, date: str, **fields: Any) -> dict[str, Any]:
    return {
        "uuid": f"uuid-{number}",
        "podcast": "Show A",
        "episode_id": number,
        "title": f"Titre {number}",
        "published_date": f"{date}T07:00:00",
        "processing_stage": "embedded",
        "summary_path": SUMMARY_URL,
        **fields,
    }


EPISODES = [_episode(1, "2024-01-10"), _episode(2, "2024-02-10")]


@pytest.fixture(autouse=True)
def database(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace every database read of the tools with an in-memory table."""

    def by_number(podcast: str, number: int) -> dict[str, Any] | None:
        matches = [e for e in EPISODES if e["episode_id"] == number]
        return matches[0] if podcast == "Show A" and matches else None

    def from_date(date_start: str, days: int = 1) -> list[dict[str, Any]]:
        if days > 1:
            return list(EPISODES)
        return [e for e in EPISODES if e["published_date"].startswith(date_start)]

    monkeypatch.setattr(podcast_lookup, "load_podcasts", lambda: [("Show A", "show-a")])
    for module in (ask_module, info_module):
        monkeypatch.setattr(module, "get_episode_by_number", by_number)
    for module in (info_module, episodes_module):
        monkeypatch.setattr(module, "get_episode_from_date", from_date)


class FakeQueryService:
    """Records the queries the tool sends to the query service."""

    def __init__(self) -> None:
        self.queries: list[dict[str, Any]] = []

    async def query(self, question: str, **filters: Any) -> str:
        self.queries.append({"question": question, **filters})
        return "## Sources (1 résultats)"


@pytest.fixture
def query_service(monkeypatch: pytest.MonkeyPatch) -> FakeQueryService:
    service = FakeQueryService()
    monkeypatch.setattr(ask_module, "get_query_service", lambda: service)
    return service


# --- ask_podcast ---------------------------------------------------------


def test_ask_searches_every_podcast_by_default(
    query_service: FakeQueryService,
) -> None:
    answer = asyncio.run(ask_podcast("Linux ?"))

    assert answer == "## Sources (1 résultats)"
    assert query_service.queries == [
        {"question": "Linux ?", "podcast": None, "episode_number": None}
    ]


def test_ask_sends_the_canonical_podcast_name(
    query_service: FakeQueryService,
) -> None:
    asyncio.run(ask_podcast("Linux ?", podcast="show-a", episode_number=2))

    assert query_service.queries == [
        {"question": "Linux ?", "podcast": "Show A", "episode_number": 2}
    ]


def test_ask_with_unknown_podcast_lists_the_known_ones(
    query_service: FakeQueryService,
) -> None:
    answer = asyncio.run(ask_podcast("Linux ?", podcast="nope"))

    assert "Podcasts disponibles: Show A" in answer
    assert query_service.queries == []


def test_ask_with_episode_number_but_no_podcast_asks_for_the_podcast(
    query_service: FakeQueryService,
) -> None:
    answer = asyncio.run(ask_podcast("Linux ?", episode_number=1))

    assert "précisez `podcast`" in answer
    assert query_service.queries == []


def test_ask_with_missing_episode_number_says_so(
    query_service: FakeQueryService,
) -> None:
    answer = asyncio.run(ask_podcast("Linux ?", podcast="Show A", episode_number=99))

    assert "n'a pas d'épisode numéro 99" in answer
    assert query_service.queries == []


def test_ask_inside_an_episode_not_indexed_yet_says_so(
    query_service: FakeQueryService, monkeypatch: pytest.MonkeyPatch
) -> None:
    pending = _episode(3, "2024-03-10", processing_stage="audio_downloaded")
    monkeypatch.setattr(ask_module, "get_episode_by_number", lambda *args: pending)

    answer = asyncio.run(ask_podcast("Linux ?", podcast="Show A", episode_number=3))

    assert "pas encore transcrit et indexé" in answer
    assert "2024-03-10" in answer
    assert query_service.queries == []


def test_ask_lets_a_query_failure_reach_the_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken_service() -> None:
        raise ConnectionError("Qdrant down")

    monkeypatch.setattr(ask_module, "get_query_service", broken_service)

    with pytest.raises(ConnectionError, match="Qdrant down"):
        asyncio.run(ask_podcast("Linux ?"))


# --- get_episode_info ----------------------------------------------------


def test_info_by_number() -> None:
    assert (
        json.loads(get_episode_info(podcast="Show A", episode_number=2))
        == (EPISODES[1])
    )


def test_info_by_date() -> None:
    info = json.loads(get_episode_info(date="2024-01-10", podcast="show-a"))

    assert info["episode_id"] == 1


def test_info_number_wins_over_date() -> None:
    info = json.loads(
        get_episode_info(date="2024-01-10", podcast="Show A", episode_number=2)
    )

    assert info["episode_id"] == 2


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"podcast": "nope", "episode_number": 1}, "Podcasts disponibles"),
        ({"podcast": "Show A", "episode_number": 0}, "episode_number starts at 1"),
        ({"podcast": "Show A", "episode_number": 99}, "has no episode number 99"),
        ({"podcast": "Show A"}, "give either an episode_number or a date"),
        ({"podcast": "Show A", "date": "2030-01-01"}, "no episode found for date"),
        ({"podcast": "Show A", "date": "not a date"}, "no episode found for date"),
    ],
)
def test_info_explains_what_was_not_found(
    arguments: dict[str, Any], message: str
) -> None:
    assert message in get_episode_info(**arguments)


def test_info_hides_a_database_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: Any) -> None:
        raise RuntimeError("password=secret")

    monkeypatch.setattr(info_module, "get_episode_by_number", broken)

    answer = get_episode_info(podcast="Show A", episode_number=1)

    assert answer == "error retrieving episode info."


# --- list_episodes -------------------------------------------------------


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("2025-07-08", (2025, 7, 8)),
        ("2025-07-08T07:00:00", (2025, 7, 8)),
        ("08/07/2025", (2025, 7, 8)),
        ("08-07-2025", (2025, 7, 8)),
        ("2025/07/08", (2025, 7, 8)),
    ],
)
def test_dates_are_read_day_first_except_iso(
    typed: str, expected: tuple[int, int, int]
) -> None:
    parsed = episodes_module.parse_date_input(typed)

    assert (parsed.year, parsed.month, parsed.day) == expected


@pytest.mark.parametrize("typed", ["", "juillet", "2025-13-40"])
def test_unreadable_date_is_none(typed: str) -> None:
    assert episodes_module.parse_date_input(typed) is None


def test_list_without_date_gives_every_episode_oldest_first() -> None:
    assert json.loads(list_episodes(beginning="", podcast="Show A")) == [
        {"episode_number": 1, "episode_name": "Titre 1", "date": "2024-01-10"},
        {"episode_number": 2, "episode_name": "Titre 2", "date": "2024-02-10"},
    ]


def test_list_from_a_date_skips_earlier_episodes() -> None:
    listed = json.loads(list_episodes(beginning="2024-02-01", podcast="show-a"))

    assert [episode["episode_number"] for episode in listed] == [2]


def test_list_leaves_out_other_podcasts(monkeypatch: pytest.MonkeyPatch) -> None:
    other = _episode(7, "2024-01-15", podcast="Show B")
    monkeypatch.setattr(
        episodes_module, "get_episode_from_date", lambda *a, **k: [*EPISODES, other]
    )

    listed = json.loads(list_episodes(beginning="", podcast="Show A"))

    assert [episode["episode_number"] for episode in listed] == [1, 2]


def test_list_with_unknown_podcast_lists_the_known_ones() -> None:
    assert "Podcasts disponibles: Show A" in list_episodes("", "nope")


def test_list_hides_a_database_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("password=secret")

    monkeypatch.setattr(episodes_module, "get_episode_from_date", broken)

    assert "secret" not in list_episodes("", "Show A")


# --- list_podcasts -------------------------------------------------------


def test_podcasts_are_listed_with_their_episode_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    overview = [{"name": "Show A", "slug": "show-a", "episode_count": 2}]
    monkeypatch.setattr(podcasts_module, "podcasts_overview", lambda: overview)

    assert json.loads(list_podcasts()) == overview


def test_podcast_list_hides_a_database_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken() -> None:
        raise RuntimeError("password=secret")

    monkeypatch.setattr(podcasts_module, "podcasts_overview", broken)

    assert "secret" not in list_podcasts()


# --- get_episode_summary -------------------------------------------------


class FakeBucket:
    """Stand-in for `CloudStorage`: one summary object, or an S3 error."""

    bucket_name = "bucket"

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.requested: list[dict[str, str]] = []

    def key_from_url(self, url: str) -> str:
        return url.removeprefix("https://bucket.example/")

    def get_client(self) -> "FakeBucket":
        return self

    def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:
        self.requested.append({"Bucket": Bucket, "Key": Key})
        if self.error is not None:
            raise self.error
        return {"Body": io.BytesIO("# Résumé".encode())}


@pytest.fixture
def bucket(monkeypatch: pytest.MonkeyPatch) -> FakeBucket:
    fake = FakeBucket()
    monkeypatch.setattr(summary_module, "get_cloud_storage", lambda: fake)
    return fake


def test_summary_is_read_from_the_bucket(bucket: FakeBucket) -> None:
    summary = asyncio.run(get_episode_summary(podcast="Show A", episode_number=1))

    assert summary == "# Résumé"
    assert bucket.requested == [
        {"Bucket": "bucket", "Key": "Show A/summaries/episode_001_summary.txt"}
    ]


def test_summary_by_date(bucket: FakeBucket) -> None:
    summary = asyncio.run(get_episode_summary(date="2024-02-10", podcast="show-a"))

    assert summary == "# Résumé"


def test_episode_without_summary_points_to_ask_podcast(
    bucket: FakeBucket, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_summary = _episode(1, "2024-01-10", summary_path=None)
    monkeypatch.setattr(info_module, "get_episode_by_number", lambda *a: no_summary)

    answer = asyncio.run(get_episode_summary(podcast="Show A", episode_number=1))

    assert "no summary stored for episode 1 of 'Show A'" in answer
    assert bucket.requested == []


def test_summary_missing_from_the_bucket_is_a_plain_error(
    bucket: FakeBucket,
) -> None:
    bucket.error = ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")

    answer = asyncio.run(get_episode_summary(podcast="Show A", episode_number=1))

    assert answer == "error: the summary of this episode could not be read."


def test_summary_of_unknown_episode_explains(bucket: FakeBucket) -> None:
    answer = asyncio.run(get_episode_summary(podcast="Show A", episode_number=99))

    assert "has no episode number 99" in answer


def test_summary_with_unknown_podcast_lists_the_known_ones(
    bucket: FakeBucket,
) -> None:
    answer = asyncio.run(get_episode_summary(podcast="nope", episode_number=1))

    assert "Podcasts disponibles: Show A" in answer


# --- server configuration ------------------------------------------------


def test_public_key_is_read_from_the_given_file(tmp_path: Any) -> None:
    key_file = tmp_path / "key.pem"
    key_file.write_text("-----BEGIN PUBLIC KEY-----")

    assert config.load_public_key(str(key_file)) == "-----BEGIN PUBLIC KEY-----"


@pytest.mark.parametrize("path", [None, ""])
def test_missing_key_path_is_refused(path: str | None) -> None:
    with pytest.raises(ValueError, match="JWT_PUBLIC_KEY_PATH"):
        config.load_public_key(path)


def test_missing_key_file_is_refused(tmp_path: Any) -> None:
    with pytest.raises(FileNotFoundError):
        config.load_public_key(str(tmp_path / "missing.pem"))


def test_query_service_is_built_once(monkeypatch: pytest.MonkeyPatch) -> None:
    built: list[SimpleNamespace] = []

    def build(config: Any) -> SimpleNamespace:
        built.append(SimpleNamespace(config=config))
        return built[-1]

    monkeypatch.setattr(config, "_service_instance", None)
    monkeypatch.setattr(config, "PodcastQueryService", build)

    assert config.get_query_service() is config.get_query_service()
    assert len(built) == 1


def test_health_route_answers_without_a_token() -> None:
    response = asyncio.run(config.health_check(None))

    assert response.status_code == 200
    assert json.loads(response.body) == {"status": "ok"}


# --- error masking -------------------------------------------------------


async def _call_through_server(tool: str, arguments: dict[str, Any]) -> Any:
    """Call a tool as a client does, over the in-memory transport."""
    async with Client(config.mcp) as client:
        return await client.call_tool(tool, arguments)


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("ask_podcast", {"question": "Linux ?", "podcast": "show-a"}),
        ("get_episode_summary", {"date": "2025-01-01", "podcast": "show-a"}),
    ],
)
def test_a_database_failure_never_reaches_the_client(
    monkeypatch: pytest.MonkeyPatch, tool: str, arguments: dict[str, Any]
) -> None:
    """Called through the server, as a client does: the tools re-raise."""

    def database_down() -> list[tuple[str, str]]:
        raise OperationalError(
            "SELECT podcasts.name", {}, Exception('server at "db.internal" failed')
        )

    monkeypatch.setattr(podcast_lookup, "load_podcasts", database_down)

    with pytest.raises(ToolError) as raised:
        asyncio.run(_call_through_server(tool, arguments))

    assert "db.internal" not in str(raised.value)
    assert "SELECT" not in str(raised.value)
