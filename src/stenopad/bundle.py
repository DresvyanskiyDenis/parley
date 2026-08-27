"""Where the app's own files live, frozen or not.

In a PyInstaller build `__file__` points inside the archive, so the
`Path(__file__).parents[3]` walk that finds the repo root in a dev tree
resolves to nonsense. Every lookup for a shipped resource — the SPA, the Swift
capture helper, `llama-server` — goes through here instead.
"""

from __future__ import annotations

import sys
from pathlib import Path


def is_frozen() -> bool:
    return getattr(sys, "frozen", False)


def resource_root() -> Path:
    """Directory that holds the bundled resources.

    Frozen: PyInstaller's extraction root, which for a one-dir build is the
    app's own `Contents/Frameworks`. Dev: the repo root.
    """
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    # <repo>/src/stenopad/bundle.py -> up 3 -> <repo>
    return Path(__file__).resolve().parents[2]
