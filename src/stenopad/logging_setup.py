"""Give the app somewhere to write down what went wrong.

Until this existed nothing configured logging at all, so every
`logger.warning(...)` in the codebase fell through to the root logger's
last-resort handler on stderr — and an .app launched from Finder has stderr
connected to /dev/null. A model that failed to load said so into the void,
which is how a failure ends up with no explanation anywhere but a guess in
the UI.

The file lives in the app's own logs directory, so a user can be asked for it
by name, and it rotates: a long-running install must not fill the disk with
its own diary.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from stenopad.config.paths import ensure_layout

_HANDLER_NAME = "stenopad-file"
_MAX_BYTES = 2 * 1024 * 1024
_BACKUPS = 3


def log_file_path() -> Path:
    return ensure_layout()["logs"] / "stenopad.log"


def configure_logging(level: int = logging.INFO) -> Path:
    """Attach a rotating file handler to the root logger. Returns its path.

    Idempotent — both the web launcher and the sidecar entry point call it,
    and a second handler would double every line.
    """
    path = log_file_path()
    root = logging.getLogger()
    for existing in root.handlers:
        if getattr(existing, "name", None) == _HANDLER_NAME:
            return path

    handler = RotatingFileHandler(path, maxBytes=_MAX_BYTES, backupCount=_BACKUPS)
    handler.name = _HANDLER_NAME
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root.addHandler(handler)
    if root.level > level or root.level == logging.NOTSET:
        root.setLevel(level)
    return path
