"""PyInstaller entry point.

A console_script is a generated shim that lives in the venv, which a frozen
build does not have. This module is the same call, in a file PyInstaller can
take as its script argument.
"""

from __future__ import annotations

import multiprocessing

from stenopad.web.launcher import main

if __name__ == "__main__":
    # uvicorn's reloader and any worker pool re-execute the interpreter; in a
    # frozen build that re-enters this file instead of Python, so the child
    # must be told it is a child.
    multiprocessing.freeze_support()
    main()
