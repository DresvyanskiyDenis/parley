"""A progress bar that lies is worse than no progress bar."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from stenopad.hf_progress import cached_bytes, hf_cache_root, pyannote_cache_root, watching


def _blob(root: Path, repo_id: str, name: str, size: int) -> None:
    blobs = root / f"models--{repo_id.replace('/', '--')}" / "blobs"
    blobs.mkdir(parents=True, exist_ok=True)
    (blobs / name).write_bytes(b"\0" * size)


def test_cached_bytes_sums_across_repos(tmp_path: Path) -> None:
    _blob(tmp_path, "acme/one", "a", 100)
    _blob(tmp_path, "acme/two", "b", 250)
    assert cached_bytes(["acme/one", "acme/two"], tmp_path) == 350


def test_cached_bytes_is_zero_for_an_absent_repo(tmp_path: Path) -> None:
    assert cached_bytes(["acme/nothing"], tmp_path) == 0


def test_cache_roots_follow_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HF_HUB_CACHE", "/tmp/hub")
    assert hf_cache_root() == Path("/tmp/hub")
    monkeypatch.delenv("HF_HUB_CACHE")
    monkeypatch.setenv("HF_HOME", "/tmp/hf")
    assert hf_cache_root() == Path("/tmp/hf/hub")
    monkeypatch.setenv("PYANNOTE_CACHE", "/tmp/pya")
    assert pyannote_cache_root() == Path("/tmp/pya")


@pytest.mark.anyio
async def test_watching_reports_bytes_as_they_land(tmp_path: Path) -> None:
    events: list[dict[str, Any]] = []
    async with watching(["acme/one"], events.append, cache_root=tmp_path, total=1000):
        _blob(tmp_path, "acme/one", "a", 400)
        await asyncio.sleep(0.7)

    assert events, "a growing cache must produce progress"
    assert events[-1]["completed"] == 400
    assert events[-1]["total"] == 1000
    assert events[-1]["status"] == "downloading"


@pytest.mark.anyio
async def test_watching_stays_silent_for_a_cached_model(tmp_path: Path) -> None:
    """Nothing downloads, so nothing may claim to be downloading."""
    _blob(tmp_path, "acme/one", "a", 400)
    events: list[dict[str, Any]] = []
    async with watching(["acme/one"], events.append, cache_root=tmp_path):
        await asyncio.sleep(0.7)
    assert events == []


@pytest.mark.anyio
async def test_watching_without_a_callback_is_a_no_op(tmp_path: Path) -> None:
    async with watching(["acme/one"], None, cache_root=tmp_path):
        pass
