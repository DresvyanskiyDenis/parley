"""The 2026-08-27 rename moved the data directory; this is the bridge."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from parley.config import paths


@pytest.fixture()
def legacy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A populated pre-rename library."""
    old = tmp_path / "Schwätzle"
    (old / "audio").mkdir(parents=True)
    (old / "audio" / "a.wav").write_bytes(b"RIFF")
    (old / "exports").mkdir()
    (old / "settings.json").write_text('{"theme": "dark"}')
    db = sqlite3.connect(old / "schwaetzle.sqlite")
    db.execute("CREATE TABLE meetings (id INTEGER PRIMARY KEY, title TEXT)")
    db.execute("INSERT INTO meetings (title) VALUES ('kickoff')")
    db.commit()
    db.close()
    monkeypatch.setattr(paths, "legacy_app_support_dir", lambda: old)
    return old


def test_adopts_the_old_library_when_there_is_no_new_one(legacy: Path, tmp_path: Path) -> None:
    root = tmp_path / "Parley"

    assert paths.adopt_legacy_library(root) is True

    db = sqlite3.connect(root / "parley.sqlite")
    assert db.execute("SELECT title FROM meetings").fetchall() == [("kickoff",)]
    db.close()
    assert (root / "audio" / "a.wav").read_bytes() == b"RIFF"
    assert (root / "settings.json").read_text() == '{"theme": "dark"}'


def test_leaves_the_old_library_where_it_is(legacy: Path, tmp_path: Path) -> None:
    """A downgrade has to keep working, so nothing is moved or deleted."""
    paths.adopt_legacy_library(tmp_path / "Parley")

    assert (legacy / "schwaetzle.sqlite").exists()
    assert (legacy / "audio" / "a.wav").exists()


def test_never_overwrites_an_existing_parley_library(legacy: Path, tmp_path: Path) -> None:
    root = tmp_path / "Parley"
    root.mkdir()
    (root / "parley.sqlite").write_bytes(b"mine")

    assert paths.adopt_legacy_library(root) is False
    assert (root / "parley.sqlite").read_bytes() == b"mine"


def test_an_explicit_data_dir_is_left_alone(
    legacy: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PARLEY_DATA_DIR is how tests get isolation; adopting would break it."""
    isolated = tmp_path / "isolated"
    monkeypatch.setenv("PARLEY_DATA_DIR", str(isolated))

    paths.ensure_layout()

    assert not (isolated / "parley.sqlite").exists()
    assert not (isolated / "audio" / "a.wav").exists()


def test_is_a_no_op_for_a_fresh_install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(paths, "legacy_app_support_dir", lambda: tmp_path / "nothing-here")

    assert paths.adopt_legacy_library(tmp_path / "Parley") is False
