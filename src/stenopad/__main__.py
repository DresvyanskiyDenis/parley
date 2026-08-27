from __future__ import annotations

import os

# GLiNER PyInstaller hang fix (problems.md #27): force single-threaded OpenMP
# BEFORE any import pulls in torch / transformers / tokenizers. In the frozen
# binary, two OpenMP runtimes otherwise deadlock during GLiNER.from_pretrained,
# hanging anonymize forever. Setting these here makes the bundled binary
# self-protecting regardless of how it is spawned — Tauri also sets them at
# spawn time (see commands/python_sidecar.rs), but the Tier-2 sidecar-e2e
# harness and any direct invocation do not. setdefault() respects an explicit
# value from the parent process. __main__.py is the PyInstaller entry point, so
# this runs before stenopad.cli imports the sidecar server (and thus torch).
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

from stenopad.cli import main  # noqa: E402  (must follow the env setup above)

if __name__ == "__main__":
    main()
