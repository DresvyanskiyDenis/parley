"""Tests for sidecar job manager."""

from __future__ import annotations

import pytest

from stenopad.sidecar.jobs import JobManager


@pytest.mark.asyncio
async def test_create_job() -> None:
    """Create job returns an event."""
    manager = JobManager()
    event = manager.create("job-1")
    assert event is not None
    assert not event.is_set()


@pytest.mark.asyncio
async def test_cancel_job() -> None:
    """Cancel sets the job event."""
    manager = JobManager()
    manager.create("job-1")
    result = manager.cancel("job-1")
    assert result is True
    assert manager.is_cancelled("job-1")


@pytest.mark.asyncio
async def test_cancel_nonexistent_job() -> None:
    """Cancel nonexistent job returns False."""
    manager = JobManager()
    result = manager.cancel("nonexistent")
    assert result is False


@pytest.mark.asyncio
async def test_is_cancelled_false_initially() -> None:
    """Job is not cancelled initially."""
    manager = JobManager()
    manager.create("job-1")
    assert not manager.is_cancelled("job-1")


@pytest.mark.asyncio
async def test_is_cancelled_after_cancel() -> None:
    """Job is cancelled after cancel()."""
    manager = JobManager()
    manager.create("job-1")
    manager.cancel("job-1")
    assert manager.is_cancelled("job-1")


@pytest.mark.asyncio
async def test_is_cancelled_nonexistent() -> None:
    """is_cancelled for nonexistent job returns False."""
    manager = JobManager()
    assert not manager.is_cancelled("nonexistent")


@pytest.mark.asyncio
async def test_remove_job() -> None:
    """Remove job removes it from tracking."""
    manager = JobManager()
    manager.create("job-1")
    manager.remove("job-1")
    assert not manager.is_cancelled("job-1")


@pytest.mark.asyncio
async def test_remove_nonexistent_job() -> None:
    """Remove nonexistent job is safe."""
    manager = JobManager()
    manager.remove("nonexistent")


@pytest.mark.asyncio
async def test_multiple_jobs() -> None:
    """Manager can track multiple jobs independently."""
    manager = JobManager()
    manager.create("job-1")
    manager.create("job-2")
    manager.cancel("job-1")
    assert manager.is_cancelled("job-1")
    assert not manager.is_cancelled("job-2")


@pytest.mark.asyncio
async def test_unique_job_ids() -> None:
    """Each job ID creates a separate event."""
    manager = JobManager()
    event1 = manager.create("job-1")
    event2 = manager.create("job-2")
    assert event1 is not event2
