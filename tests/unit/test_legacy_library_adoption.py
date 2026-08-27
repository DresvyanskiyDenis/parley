"""Two renames moved the data directory twice; this is the bridge.

Schwätzle → Parley (2026-08-27) → Stenopad. `platformdirs` derives the
directory from the application name, so each rename orphaned every existing
library. An install that lived through both has two old trees on disk and must
adopt the *newest* one.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from stenopad.config import paths


def _populate(root: Path, db_name: str, title: str) -> Path:
    (root / "audio").mkdir(parents=True)
    (root / "audio" / "a.wav").write_bytes(b"RIFF")
    (root / "exports").mkdir()
    (root / "settings.json").write_text(f'{{"theme": "{title}"}}')
    db = sqlite3.connect(root / db_name)
    db.execute("CREATE TABLE meetings (id INTEGER PRIMARY KEY, title TEXT)")
    db.execute("INSERT INTO meetings (title) VALUES (?)", (title,))
    db.commit()
    db.close()
    return root


@pytest.fixture()
def parley(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A populated library from the immediately preceding name."""
    old = _populate(tmp_path / "Parley", "parley.sqlite", "kickoff")
    monkeypatch.setattr(paths, "legacy_app_support_dirs", lambda: [(old, "parley.sqlite")])
    return old


def test_adopts_the_old_library_when_there_is_no_new_one(parley: Path, tmp_path: Path) -> None:
    root = tmp_path / "Stenopad"

    assert paths.adopt_legacy_library(root) is True

    db = sqlite3.connect(root / "stenopad.sqlite")
    assert db.execute("SELECT title FROM meetings").fetchall() == [("kickoff",)]
    db.close()
    assert (root / "audio" / "a.wav").read_bytes() == b"RIFF"
    assert (root / "settings.json").read_text() == '{"theme": "kickoff"}'


def test_prefers_the_most_recent_former_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both renames happened to this install — the Parley library is the live
    one, and the Schwätzle tree it already superseded must not win."""
    recent = _populate(tmp_path / "Parley", "parley.sqlite", "recent")
    ancient = _populate(tmp_path / "Schwätzle", "schwaetzle.sqlite", "ancient")
    monkeypatch.setattr(
        paths,
        "legacy_app_support_dirs",
        lambda: [(recent, "parley.sqlite"), (ancient, "schwaetzle.sqlite")],
    )
    root = tmp_path / "Stenopad"

    assert paths.adopt_legacy_library(root) is True

    db = sqlite3.connect(root / "stenopad.sqlite")
    assert db.execute("SELECT title FROM meetings").fetchall() == [("recent",)]
    db.close()


def test_falls_through_to_an_older_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Someone who skipped the Parley release still has a Schwätzle library."""
    ancient = _populate(tmp_path / "Schwätzle", "schwaetzle.sqlite", "ancient")
    monkeypatch.setattr(
        paths,
        "legacy_app_support_dirs",
        lambda: [(tmp_path / "Parley", "parley.sqlite"), (ancient, "schwaetzle.sqlite")],
    )
    root = tmp_path / "Stenopad"

    assert paths.adopt_legacy_library(root) is True

    db = sqlite3.connect(root / "stenopad.sqlite")
    assert db.execute("SELECT title FROM meetings").fetchall() == [("ancient",)]
    db.close()


def test_leaves_the_old_library_where_it_is(parley: Path, tmp_path: Path) -> None:
    """A downgrade has to keep working, so nothing is moved or deleted."""
    paths.adopt_legacy_library(tmp_path / "Stenopad")

    assert (parley / "parley.sqlite").exists()
    assert (parley / "audio" / "a.wav").exists()


def test_never_overwrites_an_existing_stenopad_library(parley: Path, tmp_path: Path) -> None:
    root = tmp_path / "Stenopad"
    root.mkdir()
    (root / "stenopad.sqlite").write_bytes(b"mine")

    assert paths.adopt_legacy_library(root) is False
    assert (root / "stenopad.sqlite").read_bytes() == b"mine"


def test_an_explicit_data_dir_is_left_alone(
    parley: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """STENOPAD_DATA_DIR is how tests get isolation; adopting would break it."""
    isolated = tmp_path / "isolated"
    monkeypatch.setenv("STENOPAD_DATA_DIR", str(isolated))

    paths.ensure_layout()

    assert not (isolated / "stenopad.sqlite").exists()
    assert not (isolated / "audio" / "a.wav").exists()


def test_is_a_no_op_for_a_fresh_install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        paths, "legacy_app_support_dirs", lambda: [(tmp_path / "nothing-here", "parley.sqlite")]
    )

    assert paths.adopt_legacy_library(tmp_path / "Stenopad") is False


def test_knows_both_former_names() -> None:
    """The real chain, not a fixture: skipping Parley strands a live library."""
    names = [d.name for d, _ in paths.legacy_app_support_dirs()]

    assert names == ["Parley", "Schwätzle"]
