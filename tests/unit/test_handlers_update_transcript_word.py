"""Regression tests for handle_update_transcript_word persistence path."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from stenopad.audit.logger import AuditLogger
from stenopad.models.messages import UpdateTranscriptWordRequest
from stenopad.sidecar.handlers import handle_update_transcript_word
from stenopad.sidecar.jobs import JobManager
from stenopad.storage.db import Database

_WORDS = [
    {"text": "Alice", "start": 0.0, "end": 0.5},
    {"text": "spoke", "start": 0.5, "end": 1.0},
    {"text": "clearly", "start": 1.0, "end": 1.5},
]


@pytest.mark.asyncio
async def test_update_transcript_word_persists_edit() -> None:
    """Editing one word must persist that word's new text and keep content in
    sync, while leaving every other word untouched."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db = Database(Path(tmpdir) / "test.db")
        await db.connect()
        await db.apply_schema()

        audit = AuditLogger(db)
        jobs = JobManager()

        meeting_id = "meet-word-edit-001"
        await db.create_meeting(meeting_id, "Test Meeting")
        await db.create_transcript(
            transcript_id="t-001",
            meeting_id=meeting_id,
            content="Alice spoke clearly",
            language="en",
            words_json=json.dumps(_WORDS),
        )

        results: list = []

        async def fake_send(msg):
            results.append(msg)

        request = UpdateTranscriptWordRequest(
            meeting_id=meeting_id,
            word_index=1,
            new_text="whispered",
        )
        await handle_update_transcript_word(db, audit, request, fake_send, jobs)

        assert len(results) == 1
        assert results[0].type == "update_transcript_word_complete"
        assert results[0].new_text == "whispered"

        persisted = await db.get_transcript(meeting_id)
        assert persisted is not None
        words = json.loads(persisted["words_json"])
        assert words[1]["text"] == "whispered"
        # Other words and their timings untouched.
        assert words[0] == _WORDS[0]
        assert words[2] == _WORDS[2]
        # Timing of edited word preserved.
        assert words[1]["start"] == 0.5
        assert words[1]["end"] == 1.0
        # content rebuilt from edited words.
        assert persisted["content"] == "Alice whispered clearly"

        await db.close()


@pytest.mark.asyncio
async def test_update_transcript_word_out_of_range_sends_error() -> None:
    """An out-of-range word_index must send an ErrorEvent and not mutate the DB."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db = Database(Path(tmpdir) / "test.db")
        await db.connect()
        await db.apply_schema()

        audit = AuditLogger(db)
        jobs = JobManager()

        meeting_id = "meet-word-edit-002"
        await db.create_meeting(meeting_id, "Test Meeting")
        await db.create_transcript(
            transcript_id="t-002",
            meeting_id=meeting_id,
            content="Alice spoke clearly",
            language="en",
            words_json=json.dumps(_WORDS),
        )

        results: list = []

        async def fake_send(msg):
            results.append(msg)

        request = UpdateTranscriptWordRequest(
            meeting_id=meeting_id,
            word_index=99,
            new_text="nope",
        )
        await handle_update_transcript_word(db, audit, request, fake_send, jobs)

        assert len(results) == 1
        assert results[0].type == "error"
        assert results[0].error_code == "WORD_INDEX_OUT_OF_RANGE"

        # DB must be unchanged.
        persisted = await db.get_transcript(meeting_id)
        assert persisted is not None
        assert persisted["content"] == "Alice spoke clearly"
        assert json.loads(persisted["words_json"]) == _WORDS

        await db.close()
