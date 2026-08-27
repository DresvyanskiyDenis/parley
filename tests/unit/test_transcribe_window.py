"""Unit test for the transcribe_window handler — the single-shot endpoint
used by the live-transcript poller. Heavy ML deps are monkeypatched so the
test does not load real models.
"""

from __future__ import annotations

import struct
import wave
from pathlib import Path
from typing import Any

import pytest

from stenopad.audit.logger import AuditLogger
from stenopad.models.messages import (
    OutgoingMessage,
    TranscribeWindowRequest,
    TranscribeWindowResult,
)
from stenopad.sidecar import handlers
from stenopad.sidecar.jobs import JobManager
from stenopad.storage.db import Database


@pytest.fixture
async def db(tmp_path: Path) -> Database:
    database = Database(tmp_path / "test.db")
    await database.connect()
    await database.apply_schema()
    yield database
    await database.close()


def _write_fake_wav(path: Path, seconds: float = 1.0) -> None:
    """Write a tiny stereo 16 kHz 16-bit PCM WAV with a fixed tone."""
    n_samples = int(seconds * 16000)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        frame = struct.pack("<hh", 100, 100)
        wf.writeframes(frame * n_samples)


@pytest.mark.asyncio
async def test_transcribe_window_returns_words(
    db: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The handler reads a window from the WAV, transcribes, and emits a result."""
    wav_path = tmp_path / "test.wav"
    _write_fake_wav(wav_path, seconds=0.5)

    # Mock the Parakeet transcriber so we don't load a real model.
    class FakeWord:
        def __init__(self, text: str, start: float, end: float) -> None:
            self.text = text
            self.start = start
            self.end = end

    class FakeParakeet:
        async def transcribe_file(self, audio_path: Path, language: str = "en") -> dict[str, Any]:
            return {
                "words": [FakeWord("hello", 0.0, 0.3), FakeWord("world", 0.3, 0.6)],
                "language": "en",
            }

    monkeypatch.setattr(handlers, "_get_parakeet", lambda: FakeParakeet())
    # Simulate a warm singleton — otherwise the handler emits a leading
    # Progress("Loading Parakeet model...") event (see
    # test_handlers_transcribe_window_warming for the cold-call assertion).
    monkeypatch.setattr(handlers, "_parakeet_singleton", object(), raising=True)

    request = TranscribeWindowRequest(
        request_id="req-1",
        file_path=str(wav_path),
        window_s=4.0,
        language="en",
        stt_backend="parakeet",
    )

    events: list[OutgoingMessage] = []

    async def send(msg: OutgoingMessage) -> None:
        events.append(msg)

    audit = AuditLogger(db)
    jobs = JobManager()
    await handlers.handle_transcribe_window(db, audit, request, send, jobs)

    assert len(events) == 1
    assert isinstance(events[0], TranscribeWindowResult)
    assert events[0].request_id == "req-1"
    assert [w["text"] for w in events[0].words] == ["hello", "world"]


@pytest.mark.asyncio
async def test_transcribe_window_missing_file(db: Database, tmp_path: Path) -> None:
    """Missing audio file produces an ErrorEvent, not a result."""
    request = TranscribeWindowRequest(
        request_id="req-2",
        file_path=str(tmp_path / "does-not-exist.wav"),
        stt_backend="parakeet",
    )

    events: list[OutgoingMessage] = []

    async def send(msg: OutgoingMessage) -> None:
        events.append(msg)

    audit = AuditLogger(db)
    jobs = JobManager()
    await handlers.handle_transcribe_window(db, audit, request, send, jobs)

    assert len(events) == 1
    assert events[0].type == "error"
    assert getattr(events[0], "error_code", "") == "FILE_NOT_FOUND"


@pytest.mark.asyncio
async def test_transcribe_window_short_file_returns_empty(db: Database, tmp_path: Path) -> None:
    """A WAV with only the header (no audio yet) yields an empty result, not an error."""
    wav_path = tmp_path / "empty.wav"
    # Just the 44-byte WAV header (no audio data).
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"")

    request = TranscribeWindowRequest(
        request_id="req-3",
        file_path=str(wav_path),
        stt_backend="parakeet",
    )

    events: list[OutgoingMessage] = []

    async def send(msg: OutgoingMessage) -> None:
        events.append(msg)

    audit = AuditLogger(db)
    jobs = JobManager()
    await handlers.handle_transcribe_window(db, audit, request, send, jobs)

    assert len(events) == 1
    assert isinstance(events[0], TranscribeWindowResult)
    assert events[0].words == []
