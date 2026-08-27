"""Regression tests for handle_update_speaker_label persistence path."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from stenopad.audit.logger import AuditLogger
from stenopad.models.messages import UpdateSpeakerLabelRequest
from stenopad.sidecar.handlers import handle_update_speaker_label
from stenopad.sidecar.jobs import JobManager
from stenopad.storage.db import Database


@pytest.mark.asyncio
async def test_update_speaker_label_persists_rename() -> None:
    """Renaming a speaker must persist the new label to the DB so it survives
    reload/restart (the data-loss bug this handler fixes)."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db = Database(Path(tmpdir) / "test.db")
        await db.connect()
        await db.apply_schema()

        audit = AuditLogger(db)
        jobs = JobManager()

        meeting_id = "meet-speaker-rename-001"
        await db.create_meeting(meeting_id, "Test Meeting")
        # Seed a diarized speaker with its default label.
        await db.upsert_speaker("SPEAKER_00", meeting_id, "Speaker 1")

        results: list = []

        async def fake_send(msg):
            results.append(msg)

        request = UpdateSpeakerLabelRequest(
            meeting_id=meeting_id,
            speaker_id="SPEAKER_00",
            label="Alice",
        )
        await handle_update_speaker_label(db, audit, request, fake_send, jobs)

        assert len(results) == 1
        assert results[0].type == "update_speaker_label_complete"
        assert results[0].speaker_id == "SPEAKER_00"
        assert results[0].label == "Alice"

        # Read back from the real DB: the rename round-trips.
        speakers = await db.list_speakers(meeting_id)
        assert len(speakers) == 1
        assert speakers[0]["speaker_id"] == "SPEAKER_00"
        assert speakers[0]["label"] == "Alice"

        await db.close()
