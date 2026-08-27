"""Test that handle_transcribe_window emits a Progress("Loading...") event
on the first call when the Parakeet singleton is cold (§5.5+§5.6 UAT 2026-05-20).

Single-file test — avoids the multi-file pytest hang catalogued in
problems.md #1.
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
    Progress,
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


class _FakeWord:
    def __init__(self, text: str, start: float, end: float) -> None:
        self.text = text
        self.start = start
        self.end = end


class _FakeParakeet:
    async def transcribe_file(self, audio_path: Path, language: str = "en") -> dict[str, Any]:
        return {
            "words": [_FakeWord("hi", 0.0, 0.2)],
            "language": "en",
        }


@pytest.mark.asyncio
async def test_emits_warming_progress_on_cold_call(
    db: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """First call with a cold singleton should emit Progress before the result."""
    wav_path = tmp_path / "test.wav"
    _write_fake_wav(wav_path, seconds=0.5)

    # Force cold state — make _get_parakeet appear uninitialised at handler entry.
    monkeypatch.setattr(handlers, "_parakeet_singleton", None, raising=True)
    monkeypatch.setattr(handlers, "_get_parakeet", lambda: _FakeParakeet())

    request = TranscribeWindowRequest(
        request_id="live-warming-test",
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

    # Expect: Progress(warming) first, then TranscribeWindowResult.
    assert len(events) == 2, [type(e).__name__ for e in events]
    assert isinstance(events[0], Progress)
    # Routed via request_id so the live-transcript store can filter on it
    # without colliding with the post-stop pipeline's progress events.
    assert events[0].job_id == "live-warming-test"
    assert "Loading" in events[0].message
    assert isinstance(events[1], TranscribeWindowResult)


@pytest.mark.asyncio
async def test_no_warming_event_when_singleton_already_loaded(
    db: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When the singleton is non-None, no warming Progress is emitted."""
    wav_path = tmp_path / "test.wav"
    _write_fake_wav(wav_path, seconds=0.5)

    # Pretend the singleton is already loaded — set to a non-None sentinel.
    monkeypatch.setattr(handlers, "_parakeet_singleton", object(), raising=True)
    monkeypatch.setattr(handlers, "_get_parakeet", lambda: _FakeParakeet())

    request = TranscribeWindowRequest(
        request_id="live-warm-test",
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

    # Only the result should be emitted — no Progress.
    assert len(events) == 1
    assert isinstance(events[0], TranscribeWindowResult)
