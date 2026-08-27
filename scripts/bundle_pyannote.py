#!/usr/bin/env python3
"""One-shot downloader: pull the pyannote diarization pipeline + its two
sub-models into vendor/hf_hub/ so the PyInstaller bundle can ship them
inside the .dmg. After this runs, no recipient of the app ever needs an
HF token — the models load from the bundled cache.

Prerequisites (do once, then never again):

  1. Generate a Read-scope token at https://huggingface.co/settings/tokens
  2. Click "Agree and access repository" on each of these pages while
     logged in to that account:
       - https://huggingface.co/pyannote/speaker-diarization-3.1
       - https://huggingface.co/pyannote/segmentation-3.0
       - https://huggingface.co/pyannote/wespeaker-voxceleb-resnet34-LM
  3. Run:
       export HUGGINGFACE_TOKEN=hf_...
       uv run python scripts/bundle_pyannote.py

The Makefile target `make bundle-pyannote` is the canonical entry point.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# The corporate MITM proxy installs its root only in the macOS keychain, so the
# default Python cert bundle fails. truststore routes through the keychain.
try:
    import truststore

    truststore.inject_into_ssl()
except ImportError:  # truststore is in pyproject deps; this branch is only hit in a bare shell
    pass

from huggingface_hub import snapshot_download

REPO_ROOT = Path(__file__).resolve().parent.parent
VENDOR = REPO_ROOT / "vendor" / "hf_hub"

REPOS = (
    # pyannote/speaker-diarization-3.1 is the canonical 3.x pipeline; the
    # newer "community-1" pipeline requires pyannote.audio 4.x which in turn
    # demands torch ≥2.8 — too risky a cascade for our parakeet/whisper stack.
    "pyannote/speaker-diarization-3.1",
    "pyannote/segmentation-3.0",
    "pyannote/wespeaker-voxceleb-resnet34-LM",
)


def main() -> int:
    token = os.environ.get("HUGGINGFACE_TOKEN") or os.environ.get("HF_TOKEN")
    if not token:
        print(
            "ERROR: HUGGINGFACE_TOKEN not set.\n"
            "  1. Create a token: https://huggingface.co/settings/tokens (Read scope)\n"
            "  2. Accept terms on each model page (one click each):\n"
            "       https://huggingface.co/pyannote/speaker-diarization-3.1\n"
            "       https://huggingface.co/pyannote/segmentation-3.0\n"
            "       https://huggingface.co/pyannote/wespeaker-voxceleb-resnet34-LM\n"
            "  3. export HUGGINGFACE_TOKEN=hf_...\n"
            "  4. Re-run this script (or `make bundle-pyannote`).",
            file=sys.stderr,
        )
        return 2

    VENDOR.mkdir(parents=True, exist_ok=True)
    for repo in REPOS:
        print(f"→ {repo}", flush=True)
        try:
            snapshot_download(repo_id=repo, cache_dir=str(VENDOR), token=token)
        except Exception as e:  # noqa: BLE001
            print(
                f"\n✗ Failed to download {repo}: {e}\n"
                f"  Most likely you have not accepted the gated-model terms at\n"
                f"    https://huggingface.co/{repo}\n"
                f"  Click 'Agree and access repository' while logged in, then re-run.",
                file=sys.stderr,
            )
            return 1

    sentinel = VENDOR / ".complete"
    sentinel.write_text("\n".join(REPOS) + "\n")
    print(f"\n✓ All three models cached at {VENDOR}")
    print("  The PyInstaller bundle picks them up automatically from now on.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
