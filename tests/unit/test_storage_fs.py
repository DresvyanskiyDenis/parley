"""Tests for storage.fs filesystem helpers."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import pytest

from stenopad.storage.fs import (
    meeting_audio_dir,
    meeting_prompts_dir,
    meeting_summaries_dir,
    meeting_transcript_dir,
)


@pytest.mark.asyncio
async def test_meeting_audio_dir_creates_on_demand(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Audio directory is created if it doesn't exist."""
    mock_layout = {
        "audio": tmp_path / "audio",
        "transcripts": tmp_path / "transcripts",
        "summaries": tmp_path / "summaries",
        "prompts": tmp_path / "prompts",
    }
    monkeypatch.setattr("stenopad.storage.fs.ensure_layout", Mock(return_value=mock_layout))
    audio_dir = meeting_audio_dir("meet-123")
    assert audio_dir.exists()
    assert audio_dir.name == "meet-123"
    assert audio_dir.parent.name == "audio"


@pytest.mark.asyncio
async def test_meeting_audio_dir_path_uses_meeting_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Audio directory path includes meeting ID."""
    mock_layout = {"audio": tmp_path / "audio"}
    monkeypatch.setattr("stenopad.storage.fs.ensure_layout", Mock(return_value=mock_layout))
    audio_dir = meeting_audio_dir("meet-abc")
    assert audio_dir == tmp_path / "audio" / "meet-abc"


@pytest.mark.asyncio
async def test_meeting_transcript_dir_creates_on_demand(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Transcript directory is created if it doesn't exist."""
    mock_layout = {"transcripts": tmp_path / "transcripts"}
    monkeypatch.setattr("stenopad.storage.fs.ensure_layout", Mock(return_value=mock_layout))
    transcript_dir = meeting_transcript_dir("meet-456")
    assert transcript_dir.exists()
    assert transcript_dir.name == "meet-456"


@pytest.mark.asyncio
async def test_meeting_summaries_dir_creates_on_demand(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Summaries directory is created if it doesn't exist."""
    mock_layout = {"summaries": tmp_path / "summaries"}
    monkeypatch.setattr("stenopad.storage.fs.ensure_layout", Mock(return_value=mock_layout))
    summaries_dir = meeting_summaries_dir("meet-789")
    assert summaries_dir.exists()
    assert summaries_dir.name == "meet-789"


@pytest.mark.asyncio
async def test_meeting_prompts_dir_creates_on_demand(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Prompts directory is created if it doesn't exist."""
    mock_layout = {"prompts": tmp_path / "prompts"}
    monkeypatch.setattr("stenopad.storage.fs.ensure_layout", Mock(return_value=mock_layout))
    prompts_dir = meeting_prompts_dir("meet-xyz")
    assert prompts_dir.exists()
    assert prompts_dir.name == "meet-xyz"


@pytest.mark.asyncio
async def test_meeting_audio_dir_idempotent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Calling meeting_audio_dir multiple times is safe."""
    mock_layout = {"audio": tmp_path / "audio"}
    monkeypatch.setattr("stenopad.storage.fs.ensure_layout", Mock(return_value=mock_layout))
    dir1 = meeting_audio_dir("meet-repeat")
    dir2 = meeting_audio_dir("meet-repeat")
    assert dir1 == dir2
    assert dir1.exists()


@pytest.mark.asyncio
async def test_write_read_audio_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Write audio file and read it back."""
    mock_layout = {"audio": tmp_path / "audio"}
    monkeypatch.setattr("stenopad.storage.fs.ensure_layout", Mock(return_value=mock_layout))
    audio_dir = meeting_audio_dir("meet-audio-test")
    audio_file = audio_dir / "recording.wav"
    audio_file.write_bytes(b"fake audio data")
    assert audio_file.read_bytes() == b"fake audio data"


@pytest.mark.asyncio
async def test_multiple_meetings_separate_dirs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Different meetings get separate directories."""
    mock_layout = {"audio": tmp_path / "audio"}
    monkeypatch.setattr("stenopad.storage.fs.ensure_layout", Mock(return_value=mock_layout))
    dir1 = meeting_audio_dir("meet-a")
    dir2 = meeting_audio_dir("meet-b")
    assert dir1 != dir2
    assert dir1.name == "meet-a"
    assert dir2.name == "meet-b"
