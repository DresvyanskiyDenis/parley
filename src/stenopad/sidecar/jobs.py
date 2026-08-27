from __future__ import annotations

import asyncio


class JobManager:
    """Manager for job cancellation events."""

    def __init__(self) -> None:
        self.jobs: dict[str, asyncio.Event] = {}

    def create(self, job_id: str) -> asyncio.Event:
        """Create a new job cancellation event."""
        event = asyncio.Event()
        self.jobs[job_id] = event
        return event

    def cancel(self, job_id: str) -> bool:
        """Cancel a job by setting its event."""
        if job_id in self.jobs:
            self.jobs[job_id].set()
            return True
        return False

    def is_cancelled(self, job_id: str) -> bool:
        """Check if a job is cancelled."""
        event = self.jobs.get(job_id)
        return event.is_set() if event else False

    def remove(self, job_id: str) -> None:
        """Remove a job from tracking."""
        self.jobs.pop(job_id, None)
