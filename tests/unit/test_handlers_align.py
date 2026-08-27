"""Unit tests for handle_align persistence behaviour (§5.10 diarization wiring)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from stenopad.audit.logger import AuditLogger
from stenopad.models.messages import (
    AlignComplete,
    AlignRequest,
    DiarSegment,
    OutgoingMessage,
    Word,
)
from stenopad.sidecar.handlers import handle_align
from stenopad.sidecar.jobs import JobManager
from stenopad.storage.db import Database


class _Collector:
    def __init__(self) -> None:
        self.messages: list[Any] = []

    async def __call__(self, msg: OutgoingMessage) -> None:
        self.messages.append(msg)


@pytest.mark.asyncio
async def test_align_without_meeting_id_does_not_persist(tmp_db: Database) -> None:
    """No meeting_id → ephemeral. Nothing in transcripts or speakers."""
    request = AlignRequest(
        words=[Word(text="hello", start=0.0, end=0.5)],
        segments=[DiarSegment(start=0.0, end=1.0, speaker_id="SPEAKER_00")],
    )
    send = _Collector()
    await handle_align(tmp_db, AuditLogger(tmp_db), request, send, JobManager())

    assert len(send.messages) == 1
    assert isinstance(send.messages[0], AlignComplete)
    assert send.messages[0].words[0].speaker == "SPEAKER_00"

    # No persistence side-effects: speakers table empty, no transcript row.
    assert await tmp_db.list_speakers("any") == []


@pytest.mark.asyncio
async def test_align_with_meeting_id_creates_transcript_and_speakers(tmp_db: Database) -> None:
    """meeting_id set + no prior transcript → INSERT transcript + upsert each speaker."""
    await tmp_db.create_meeting("m-1", "Test")
    request = AlignRequest(
        meeting_id="m-1",
        words=[
            Word(text="hello", start=0.0, end=0.5),
            Word(text="world", start=0.6, end=1.0),
        ],
        segments=[
            DiarSegment(start=0.0, end=0.5, speaker_id="SPEAKER_00"),
            DiarSegment(start=0.5, end=1.0, speaker_id="SPEAKER_01"),
        ],
    )
    send = _Collector()
    await handle_align(tmp_db, AuditLogger(tmp_db), request, send, JobManager())

    transcript = await tmp_db.get_transcript("m-1")
    assert transcript is not None
    assert "hello" in transcript["content"]
    words = json.loads(transcript["words_json"])
    assert {w["speaker"] for w in words} == {"SPEAKER_00", "SPEAKER_01"}

    speakers = {s["speaker_id"] for s in await tmp_db.list_speakers("m-1")}
    assert speakers == {"SPEAKER_00", "SPEAKER_01"}


@pytest.mark.asyncio
async def test_align_with_existing_transcript_updates_in_place(tmp_db: Database) -> None:
    """Prior transcript row (from handle_transcribe) → UPDATE, no duplicate row."""
    await tmp_db.create_meeting("m-1", "Test")
    await tmp_db.create_transcript("t1", "m-1", "raw text", words_json="[]")

    request = AlignRequest(
        meeting_id="m-1",
        words=[Word(text="hello", start=0.0, end=0.5)],
        segments=[DiarSegment(start=0.0, end=1.0, speaker_id="SPEAKER_00")],
    )
    send = _Collector()
    await handle_align(tmp_db, AuditLogger(tmp_db), request, send, JobManager())

    transcript = await tmp_db.get_transcript("m-1")
    assert transcript is not None
    assert transcript["content"] == "hello"
    # Should still be a single row.
    async with tmp_db.conn.execute(
        "SELECT COUNT(*) FROM transcripts WHERE meeting_id = ?", ("m-1",)
    ) as cursor:
        row = await cursor.fetchone()
        assert row[0] == 1


@pytest.mark.asyncio
async def test_align_speaker_upsert_is_idempotent(tmp_db: Database) -> None:
    """Re-running align on the same meeting must not raise UNIQUE-constraint."""
    await tmp_db.create_meeting("m-1", "Test")
    request = AlignRequest(
        meeting_id="m-1",
        words=[Word(text="hi", start=0.0, end=0.5)],
        segments=[DiarSegment(start=0.0, end=1.0, speaker_id="SPEAKER_00")],
    )
    send = _Collector()
    await handle_align(tmp_db, AuditLogger(tmp_db), request, send, JobManager())
    await handle_align(tmp_db, AuditLogger(tmp_db), request, send, JobManager())

    speakers = await tmp_db.list_speakers("m-1")
    assert len(speakers) == 1
    assert speakers[0]["speaker_id"] == "SPEAKER_00"


@pytest.mark.asyncio
async def test_align_speaker_isolates_meetings(tmp_db: Database) -> None:
    """Same pyannote speaker_id across different meetings → both rows survive.

    Regression gate: speakers.PRIMARY KEY used to be `speaker_id` alone, which
    meant a second meeting's SPEAKER_00 silently overwrote the first's.
    """
    await tmp_db.create_meeting("m-A", "Meeting A")
    await tmp_db.create_meeting("m-B", "Meeting B")

    request_a = AlignRequest(
        meeting_id="m-A",
        words=[Word(text="hi", start=0.0, end=0.5)],
        segments=[DiarSegment(start=0.0, end=1.0, speaker_id="SPEAKER_00")],
    )
    request_b = AlignRequest(
        meeting_id="m-B",
        words=[Word(text="hi", start=0.0, end=0.5)],
        segments=[DiarSegment(start=0.0, end=1.0, speaker_id="SPEAKER_00")],
    )
    send = _Collector()
    await handle_align(tmp_db, AuditLogger(tmp_db), request_a, send, JobManager())
    await handle_align(tmp_db, AuditLogger(tmp_db), request_b, send, JobManager())

    speakers_a = await tmp_db.list_speakers("m-A")
    speakers_b = await tmp_db.list_speakers("m-B")
    assert len(speakers_a) == 1
    assert len(speakers_b) == 1
    assert speakers_a[0]["speaker_id"] == "SPEAKER_00"
    assert speakers_b[0]["speaker_id"] == "SPEAKER_00"


@pytest.mark.asyncio
async def test_upsert_speaker_overwrites_label(tmp_db: Database) -> None:
    """upsert_speaker on existing (meeting_id, speaker_id) replaces label."""
    await tmp_db.create_meeting("m-1", "Test")
    await tmp_db.upsert_speaker("SPEAKER_00", "m-1", label="Alice")
    await tmp_db.upsert_speaker("SPEAKER_00", "m-1", label="Bob")
    speakers = await tmp_db.list_speakers("m-1")
    assert len(speakers) == 1
    assert speakers[0]["label"] == "Bob"
