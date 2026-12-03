"""Tests for the local filesystem storage."""

from pathlib import Path

import pytest

from src.storage.local import LocalStorage


@pytest.fixture
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> LocalStorage:
    """A storage whose relative `data/` paths land in a temporary directory."""
    monkeypatch.chdir(tmp_path)
    return LocalStorage()


def test_saved_file_can_be_read_back(storage: LocalStorage, tmp_path: Path) -> None:
    saved = storage.save_file(str(tmp_path), "note.txt", "bonjour")

    assert Path(saved).read_text() == "bonjour"
    assert Path(saved).is_absolute()


def test_file_exist_sees_a_saved_file(storage: LocalStorage, tmp_path: Path) -> None:
    storage.save_file(f"{tmp_path}/", "note.txt", "bonjour")

    assert storage.file_exist(str(tmp_path), "note.txt") is True


def test_file_exist_is_false_for_a_missing_file(
    storage: LocalStorage, tmp_path: Path
) -> None:
    assert storage.file_exist(str(tmp_path), "missing.txt") is False


def test_file_exist_is_false_for_a_directory(
    storage: LocalStorage, tmp_path: Path
) -> None:
    (tmp_path / "folder").mkdir()

    assert storage.file_exist(str(tmp_path), "folder") is False


def test_saving_into_a_missing_workspace_fails(
    storage: LocalStorage, tmp_path: Path
) -> None:
    with pytest.raises(RuntimeError, match="Error saving file to local storage"):
        storage.save_file(str(tmp_path / "missing"), "note.txt", "bonjour")


def test_episode_workspace_is_created_with_a_padded_number(
    storage: LocalStorage, tmp_path: Path
) -> None:
    workspace = storage.create_episode_workspace(7)

    assert workspace == "data/transcripts/episode_007/"
    assert (tmp_path / workspace).is_dir()


def test_episode_workspace_without_a_number_uses_zero(storage: LocalStorage) -> None:
    assert storage.create_episode_workspace(None) == "data/transcripts/episode_000/"
