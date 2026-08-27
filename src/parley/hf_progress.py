"""Watch the HuggingFace cache grow while a model loads.

`hf_hub_download` and `from_pretrained` take no progress callback, so the
prefetch handlers could only ever report a status word. A spinner with no
number is how a working app gets killed by an impatient user — which is exactly
the complaint this exists to answer.

Progress is therefore *observed* rather than reported: the expected total comes
from the repo metadata, and the completed count from the size of the cache's
blob directories while the load runs. Reading the effect rather than the
mechanism is what makes this survive huggingface_hub renaming its internals.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from collections.abc import AsyncIterator, Callable, Iterable
from pathlib import Path
from typing import Any

_POLL = 0.5

ProgressFn = Callable[[dict[str, Any]], None]


def hf_cache_root() -> Path:
    """The cache huggingface_hub will actually write to."""
    if "HF_HUB_CACHE" in os.environ:
        return Path(os.environ["HF_HUB_CACHE"])
    if "HF_HOME" in os.environ:
        return Path(os.environ["HF_HOME"]) / "hub"
    return Path.home() / ".cache" / "huggingface" / "hub"


def pyannote_cache_root() -> Path:
    """pyannote keeps its own cache, and the bundle may repoint it."""
    override = os.environ.get("PYANNOTE_CACHE")
    if override:
        return Path(override)
    return Path.home() / ".cache" / "torch" / "pyannote"


def cached_bytes(repo_ids: Iterable[str], cache_root: Path) -> int:
    """Bytes on disk for these repos — complete blobs and in-flight alike."""
    total = 0
    for repo_id in repo_ids:
        blobs = cache_root / f"models--{repo_id.replace('/', '--')}" / "blobs"
        if not blobs.is_dir():
            continue
        for entry in blobs.iterdir():
            try:
                total += entry.stat().st_size
            except OSError:
                continue
    return total


def expected_bytes(repo_id: str, filename: str | None = None) -> int | None:
    """Bytes the repo should end up occupying, or None if it will not say.

    Network call. Returns None on any failure — a missing total downgrades the
    bar to indeterminate, it never blocks the download.
    """
    try:
        from huggingface_hub import HfApi

        info = HfApi().model_info(repo_id, files_metadata=True)
    except Exception:
        return None
    sizes = [
        s.size
        for s in (info.siblings or [])
        if s.size and (filename is None or s.rfilename == filename)
    ]
    return sum(sizes) if sizes else None


@contextlib.asynccontextmanager
async def watching(
    repo_ids: Iterable[str],
    on_progress: ProgressFn | None,
    *,
    cache_root: Path | None = None,
    total: int | None = None,
) -> AsyncIterator[None]:
    """Emit byte progress for the duration of the block.

    Silent when nothing grows — a model already in cache loads without ever
    claiming to download.
    """
    repos = list(repo_ids)
    root = cache_root or hf_cache_root()
    if on_progress is None:
        yield
        return

    baseline = cached_bytes(repos, root)

    async def poll() -> None:
        while True:
            await asyncio.sleep(_POLL)
            grown = cached_bytes(repos, root) - baseline
            if grown > 0:
                on_progress(
                    {
                        "status": "downloading",
                        "completed": grown,
                        "total": total,
                        "file": repos[0] if repos else None,
                    }
                )

    task = asyncio.create_task(poll())
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
