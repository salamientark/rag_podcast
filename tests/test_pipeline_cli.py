"""What the pipeline CLI prints and the exit code it returns."""

import argparse
import asyncio
import logging
from types import SimpleNamespace
from typing import Any

import pytest

from src.pipeline import __main__ as cli

PODCAST = SimpleNamespace(
    id=1, name="Show A", slug="show-a", feed_url="https://feed.example"
)


def arguments(**overrides: Any) -> argparse.Namespace:
    """CLI arguments as `parse_arguments` returns them, with defaults."""
    values = {
        "full": False,
        "episode_id": None,
        "limit": 5,
        "stages": None,
        "podcast": "show-a",
        "force": False,
        "dry_run": False,
        "verbose": False,
        "no_cloud": False,
        "no_cloud_audio": False,
        **overrides,
    }
    return argparse.Namespace(**values)


def test_dry_run_total_does_not_count_failed_episodes_twice(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        cli,
        "count_episodes_by_stage",
        lambda podcast_id: {"SYNCED": 2, "EMBEDDED": 3, "failed": 1},
    )

    cli.print_dry_run_summary(arguments(), PODCAST, logging.getLogger("test"))

    out = capsys.readouterr().out
    assert "Total episodes: 5" in out
    assert "failed: 1" in out


def failing_run(failures: list[dict[str, Any]]):
    """A `run_pipeline` stand-in that returns the given failures."""

    async def run(**kwargs: Any) -> list[dict[str, Any]]:
        return failures

    return run


def test_clean_run_exits_zero(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "run_pipeline", failing_run([]))

    code = asyncio.run(
        cli.execute_pipeline(arguments(), PODCAST, logging.getLogger("test"))
    )

    assert code == 0
    assert "COMPLETED SUCCESSFULLY" in capsys.readouterr().out


def test_failed_episodes_are_reported_and_exit_non_zero(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    failures = [{"episode_id": 1}, {"episode_id": 2}]
    monkeypatch.setattr(cli, "run_pipeline", failing_run(failures))

    code = asyncio.run(
        cli.execute_pipeline(arguments(), PODCAST, logging.getLogger("test"))
    )

    out = capsys.readouterr()
    assert code == cli.EXIT_EPISODE_FAILURES != 0
    assert "2 episode(s) failed" in out.err
    assert "COMPLETED SUCCESSFULLY" not in out.out


def test_crashed_run_exits_one(monkeypatch: pytest.MonkeyPatch) -> None:
    async def crash(**kwargs: Any) -> list[dict[str, Any]]:
        raise RuntimeError("feed down")

    monkeypatch.setattr(cli, "run_pipeline", crash)

    code = asyncio.run(
        cli.execute_pipeline(arguments(), PODCAST, logging.getLogger("test"))
    )

    assert code == 1


def test_main_exits_with_the_failure_code(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "parse_arguments", lambda: arguments())
    monkeypatch.setattr(
        cli, "setup_logging", lambda **kwargs: logging.getLogger("test")
    )
    monkeypatch.setattr(cli, "validate_podcast", lambda name: (True, PODCAST))
    monkeypatch.setattr(cli, "check_retry_budget", lambda: None)
    monkeypatch.setattr(cli, "run_pipeline", failing_run([{"episode_id": 1}]))

    with pytest.raises(SystemExit) as exit_info:
        asyncio.run(cli.main())

    assert exit_info.value.code == cli.EXIT_EPISODE_FAILURES
