"""Unit tests for the browser-capture upload path."""

from __future__ import annotations

import shutil
import subprocess
import wave
from pathlib import Path

import pytest

from stenopad.web import uploads
from stenopad.web.uploads import (
    MAX_CHUNK_BYTES,
    TARGET_CHANNELS,
    TARGET_SAMPLE_RATE,
    UploadError,
    UploadManager,
    wav_duration_seconds,
)


@pytest.fixture
def manager(tmp_path: Path) -> UploadManager:
    return UploadManager(tmp_path / "audio")


def test_start_creates_an_empty_part_file(manager: UploadManager) -> None:
    session = manager.start("standup")
    assert session.part_path.name == "standup.webm.part"
    assert session.part_path.read_bytes() == b""
    assert session.output_path.name == "standup.wav"


def test_start_truncates_an_abandoned_attempt(manager: UploadManager) -> None:
    first = manager.start("standup")
    first.part_path.write_bytes(b"stale bytes")
    second = manager.start("standup")
    assert second.part_path.read_bytes() == b""


def test_session_ids_are_unguessable(manager: UploadManager) -> None:
    ids = {manager.start(f"m{i}").session_id for i in range(32)}
    assert len(ids) == 32
    assert all(len(session_id) >= 16 for session_id in ids)


async def test_chunks_append_in_order(manager: UploadManager) -> None:
    session = manager.start("standup")
    for chunk in (b"one", b"two", b"three"):
        await manager.append(session.session_id, chunk)
    assert session.part_path.read_bytes() == b"onetwothree"
    assert session.bytes_received == 11


async def test_unknown_session_is_rejected(manager: UploadManager) -> None:
    with pytest.raises(UploadError, match="Unknown upload session"):
        await manager.append("not-a-session", b"x")


async def test_oversized_chunk_is_rejected(manager: UploadManager) -> None:
    session = manager.start("standup")
    with pytest.raises(UploadError, match="exceeds"):
        await manager.append(session.session_id, b"x" * (MAX_CHUNK_BYTES + 1))


async def test_finishing_an_empty_session_fails_and_cleans_up(manager: UploadManager) -> None:
    session = manager.start("standup")
    with pytest.raises(UploadError, match="No audio"):
        await manager.finish(session.session_id)
    assert not session.part_path.exists()


async def test_finish_transcodes_and_removes_the_part_file(
    manager: UploadManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake_transcode(source: Path, destination: Path) -> None:
        write_silence(destination, seconds=2)

    monkeypatch.setattr(uploads, "transcode_to_wav", fake_transcode)

    session = manager.start("standup")
    await manager.append(session.session_id, b"webm bytes")
    output, duration = await manager.finish(session.session_id)

    assert output == session.output_path
    assert duration == pytest.approx(2.0)
    assert not session.part_path.exists()
    # The session is gone, so a replayed finish cannot transcode twice.
    with pytest.raises(UploadError, match="Unknown upload session"):
        await manager.finish(session.session_id)


def test_discard_removes_the_partial_recording(manager: UploadManager) -> None:
    session = manager.start("standup")
    session.part_path.write_bytes(b"partial")
    manager.discard(session.session_id)
    assert not session.part_path.exists()


async def test_transcode_reports_a_missing_ffmpeg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Leaving a .webm behind would surface much later as an unplayable meeting.
    monkeypatch.setattr(uploads.shutil, "which", lambda _name: None)
    with pytest.raises(UploadError, match="ffmpeg is required"):
        await uploads.transcode_to_wav(tmp_path / "in.webm", tmp_path / "out.wav")


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
async def test_transcode_produces_the_format_the_pipeline_reads(tmp_path: Path) -> None:
    # The transcription stack opens WAVs with the `wave` module, so the format
    # has to match what the Swift helper writes: 16 kHz stereo PCM.
    source = tmp_path / "in.webm"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1",
            "-c:a",
            "libopus",
            str(source),
        ],
        check=True,
        capture_output=True,
    )
    destination = tmp_path / "out.wav"
    await uploads.transcode_to_wav(source, destination)

    with wave.open(str(destination), "rb") as handle:
        assert handle.getframerate() == TARGET_SAMPLE_RATE
        assert handle.getnchannels() == TARGET_CHANNELS
        assert handle.getsampwidth() == 2
    assert wav_duration_seconds(destination) == pytest.approx(1.0, abs=0.1)


def write_silence(path: Path, seconds: int) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(TARGET_CHANNELS)
        handle.setsampwidth(2)
        handle.setframerate(TARGET_SAMPLE_RATE)
        handle.writeframes(b"\x00\x00\x00\x00" * TARGET_SAMPLE_RATE * seconds)
