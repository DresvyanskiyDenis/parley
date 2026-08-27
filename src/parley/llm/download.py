"""Fetch the GGUF into the HuggingFace cache, with real byte progress.

The other prefetch kinds report a coarse status because their weights arrive as
a dozen small files. The GGUF is a single 2.8 GB blob behind a button the user
is watching, so "downloading" with no number is not good enough.

`hf_hub_download` takes no progress callback, so the size is observed rather
than reported: the expected total comes from the repo metadata, and the
progress comes from the size of the cache's blob directory while the download
runs in a worker thread. That reads the effect rather than the mechanism, which
is why it survives huggingface_hub renaming its own internals.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Callable

_POLL = 0.5

ProgressFn = Callable[[dict[str, Any]], None]


def _expected_size(repo_id: str, filename: str) -> int | None:
    """Bytes the file should end up being, or None if the repo won't say."""
    from huggingface_hub import HfApi

    try:
        info = HfApi().model_info(repo_id, files_metadata=True)
    except Exception:
        return None
    for sibling in info.siblings or []:
        if sibling.rfilename == filename:
            return sibling.size
    return None


def _cached_bytes(repo_id: str, cache_dir: Path) -> int:
    """Bytes on disk for this repo, complete and in-flight alike."""
    blobs = cache_dir / f"models--{repo_id.replace('/', '--')}" / "blobs"
    if not blobs.is_dir():
        return 0
    total = 0
    for entry in blobs.iterdir():
        try:
            total += entry.stat().st_size
        except OSError:
            continue
    return total


async def download_gguf(
    repo_id: str,
    filename: str,
    on_progress: ProgressFn | None = None,
) -> Path:
    """Download `filename` from `repo_id` into the default HuggingFace cache."""
    from huggingface_hub import hf_hub_download
    from huggingface_hub.constants import HF_HUB_CACHE

    cache_dir = Path(HF_HUB_CACHE)

    def report(status: str, completed: int | None, total: int | None) -> None:
        if on_progress:
            on_progress(
                {"status": status, "completed": completed, "total": total, "file": filename}
            )

    report("resolving", None, None)
    loop = asyncio.get_running_loop()
    total = await loop.run_in_executor(None, _expected_size, repo_id, filename)
    baseline = _cached_bytes(repo_id, cache_dir)

    task = loop.run_in_executor(None, hf_hub_download, repo_id, filename)
    while not task.done():
        done, pending = await asyncio.wait({task}, timeout=_POLL)
        if done:
            break
        grown = max(0, _cached_bytes(repo_id, cache_dir) - baseline)
        report("downloading", grown, total)

    path = Path(await task)
    report("downloading", total, total)
    return path
