"""A meeting must know how long it was.

The Swift helper reports `durationSec` on stop and the protocol carries
`duration_seconds`, but the web client never passed it, so 44 of 53 meetings
in a real library had a NULL duration and the list could not show lengths.
Deriving it from the WAV covers every client and every capture path.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from stenopad.models.messages import CreateMeetingRequest
from stenopad.sidecar import handlers
from stenopad.storage.db import Database

FIXTURE = Path(__file__).parent.parent / "fixtures" / "speech_7s.wav"


@pytest.fixture
async def db(tmp_path: Path):
    database = Database(tmp_path / "t.sqlite")
    await database.connect()
    await database.apply_schema()
    yield database
    await database.close()


@pytest.mark.asyncio
async def test_duration_is_derived_from_the_wav_when_the_client_omits_it(
    db: Database, tmp_path: Path
) -> None:
    wav = tmp_path / "m.wav"
    shutil.copy(FIXTURE, wav)

    await handlers.handle_create_meeting(
        db,
        AsyncMock(),
        CreateMeetingRequest(meeting_id="m1", title="T", audio_path=str(wav)),
        AsyncMock(),
        AsyncMock(),
    )

    meeting = await db.get_meeting("m1")
    assert meeting is not None
    assert meeting["duration_seconds"] == pytest.approx(7.0, abs=0.5)


@pytest.mark.asyncio
async def test_an_explicit_duration_wins_over_the_wav(db: Database, tmp_path: Path) -> None:
    wav = tmp_path / "m.wav"
    shutil.copy(FIXTURE, wav)

    await handlers.handle_create_meeting(
        db,
        AsyncMock(),
        CreateMeetingRequest(
            meeting_id="m2", title="T", audio_path=str(wav), duration_seconds=99.0
        ),
        AsyncMock(),
        AsyncMock(),
    )

    meeting = await db.get_meeting("m2")
    assert meeting is not None
    assert meeting["duration_seconds"] == 99.0


@pytest.mark.asyncio
async def test_an_unreadable_audio_file_does_not_fail_the_meeting(
    db: Database, tmp_path: Path
) -> None:
    bogus = tmp_path / "not.wav"
    bogus.write_bytes(b"nope")

    await handlers.handle_create_meeting(
        db,
        AsyncMock(),
        CreateMeetingRequest(meeting_id="m3", title="T", audio_path=str(bogus)),
        AsyncMock(),
        AsyncMock(),
    )

    meeting = await db.get_meeting("m3")
    assert meeting is not None
    assert meeting["duration_seconds"] is None
