from __future__ import annotations

import logging
import os
import shutil
import sqlite3
import uuid
from pathlib import Path

import platformdirs

APP_NAME = "Parley"

# The app was called Schwätzle until 2026-08-27. Renaming it moved the data
# directory out from under every existing install, which would have looked
# like "my whole library is gone" rather than like a rebrand.
_LEGACY_APP_NAME = "Schwätzle"
_LEGACY_DB_NAME = "schwaetzle.sqlite"
_LEGACY_SUBDIRS = ("audio", "transcripts", "summaries", "prompts", "exports")

log = logging.getLogger(__name__)


def app_support_dir() -> Path:
    """Return the main application support directory.

    PARLEY_DATA_DIR overrides it, which is how tests get an isolated
    database and audio tree instead of trampling the user's real library.
    """
    override = os.environ.get("PARLEY_DATA_DIR")
    if override:
        return Path(override).expanduser()
    return Path(platformdirs.user_data_dir(APP_NAME, appauthor=False, roaming=False))


def legacy_app_support_dir() -> Path:
    """Where the app kept its data before the rename."""
    return Path(platformdirs.user_data_dir(_LEGACY_APP_NAME, appauthor=False, roaming=False))


def adopt_legacy_library(root: Path) -> bool:
    """Copy a pre-rename library into *root*, once. True if anything moved.

    Nothing is deleted and nothing is overwritten: the old tree stays exactly
    where it is, so an older build still finds its own library, and a Parley
    database that already exists is left alone. The database is copied through
    sqlite's backup API rather than as a file, because the old app may still
    be holding it open with a WAL that a plain copy would miss.
    """
    if (root / "parley.sqlite").exists():
        return False
    legacy = legacy_app_support_dir()
    legacy_db = legacy / _LEGACY_DB_NAME
    if not legacy_db.exists():
        return False

    root.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(f"file:{legacy_db}?mode=ro", uri=True)
    try:
        target = sqlite3.connect(root / "parley.sqlite")
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()

    for name in _LEGACY_SUBDIRS:
        src = legacy / name
        if src.is_dir():
            shutil.copytree(src, root / name, dirs_exist_ok=True)
    settings = legacy / "settings.json"
    if settings.is_file() and not (root / "settings.json").exists():
        shutil.copy2(settings, root / "settings.json")

    log.info("adopted the pre-rename library from %s", legacy)
    return True


def ensure_layout() -> dict[str, Path]:
    """Create the app directory layout and return paths."""
    root = app_support_dir()
    # Only the real library gets the pre-rename bridge. PARLEY_DATA_DIR means
    # "use exactly this directory" — tests set it precisely to be isolated,
    # and copying the user's meetings in would make them anything but.
    if not os.environ.get("PARLEY_DATA_DIR"):
        adopt_legacy_library(root)
    layout = {
        "root": root,
        "audio": root / "audio",
        "transcripts": root / "transcripts",
        "summaries": root / "summaries",
        "prompts": root / "prompts",
        "models": root / "models",
        "logs": root / "logs",
        "db": root / "parley.sqlite",
    }
    for key, p in layout.items():
        if key == "db":
            continue
        p.mkdir(parents=True, exist_ok=True)
    return layout


def short_socket_path() -> Path:
    """macOS limits UDS paths to ~104 chars; place in /tmp."""
    return Path(f"/tmp/parley-{os.getuid()}-{uuid.uuid4().hex[:8]}.sock")
