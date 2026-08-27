"""Unit tests for prefetch model progress tracking."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from stenopad.models.messages import (
    PrefetchModelProgress,
    PrefetchModelRequest,
    PrefetchModelResult,
)
from stenopad.sidecar._prefetch import handle_prefetch_model


@pytest.fixture
def mock_db():
    """Mock database."""
    return MagicMock()


@pytest.fixture
def mock_audit():
    """Mock audit logger."""
    return MagicMock()


@pytest.fixture
def mock_jobs():
    """Mock job manager."""
    return MagicMock()


@pytest.fixture
def mock_send():
    """Mock send callback that captures all calls."""
    return AsyncMock()


@pytest.mark.asyncio
async def test_prefetch_whisper_emits_progress(mock_db, mock_audit, mock_jobs, mock_send):
    """Test that prefetch emits starting, loaded, done events for Whisper."""
    request = PrefetchModelRequest(request_id="test-req-1", job_id="test-job-1", kind="stt_whisper")

    # Mock WhisperTranscriber._ensure_runtime to call on_progress
    with patch("stenopad.sidecar._prefetch.WhisperTranscriber") as MockWhisper:
        mock_instance = MockWhisper.return_value

        async def fake_ensure_runtime(on_progress=None):
            if on_progress:
                on_progress({"status": "loading", "completed": None, "total": None, "file": None})
                on_progress({"status": "loaded", "completed": None, "total": None, "file": None})
            return MagicMock()

        mock_instance._ensure_runtime = fake_ensure_runtime

        await handle_prefetch_model(mock_db, mock_audit, request, mock_send, mock_jobs)

    # Verify calls: starting (from handler), loading (from _ensure_runtime), loaded, done
    assert mock_send.call_count >= 4
    calls = [call[0][0] for call in mock_send.call_args_list]

    # Check that we got progress events
    progress_events = [c for c in calls if isinstance(c, PrefetchModelProgress)]
    assert len(progress_events) >= 4

    # First event should be starting
    assert progress_events[0].status == "starting"
    assert progress_events[0].kind == "stt_whisper"

    # Last progress event before result should be done
    result_events = [c for c in calls if isinstance(c, PrefetchModelResult)]
    assert len(result_events) == 1
    assert result_events[0].ok is True


@pytest.mark.asyncio
async def test_prefetch_parakeet_emits_progress(mock_db, mock_audit, mock_jobs, mock_send):
    """Test that prefetch emits starting, loaded, done events for Parakeet."""
    request = PrefetchModelRequest(
        request_id="test-req-2", job_id="test-job-2", kind="stt_parakeet"
    )

    with patch("stenopad.sidecar._prefetch.ParakeetTranscriber") as MockParakeet:
        mock_instance = MockParakeet.return_value

        async def fake_ensure_model(on_progress=None):
            if on_progress:
                on_progress({"status": "loading", "completed": None, "total": None, "file": None})
                on_progress({"status": "loaded", "completed": None, "total": None, "file": None})
            return MagicMock()

        mock_instance._ensure_model = fake_ensure_model

        await handle_prefetch_model(mock_db, mock_audit, request, mock_send, mock_jobs)

    assert mock_send.call_count >= 4
    calls = [call[0][0] for call in mock_send.call_args_list]
    progress_events = [c for c in calls if isinstance(c, PrefetchModelProgress)]
    assert len(progress_events) >= 4
    assert progress_events[0].status == "starting"
    assert progress_events[0].kind == "stt_parakeet"


@pytest.mark.asyncio
async def test_prefetch_diarization_emits_progress(mock_db, mock_audit, mock_jobs, mock_send):
    """Test that prefetch emits starting, loaded, done events for diarization."""
    request = PrefetchModelRequest(request_id="test-req-3", job_id="test-job-3", kind="diarization")

    with patch("stenopad.sidecar._prefetch.PyannoteDiarizer") as MockPyannote:
        mock_instance = MockPyannote.return_value

        async def fake_ensure_pipeline(on_progress=None):
            if on_progress:
                on_progress({"status": "loading", "completed": None, "total": None, "file": None})
                on_progress({"status": "loaded", "completed": None, "total": None, "file": None})
            return MagicMock()

        mock_instance._ensure_pipeline = fake_ensure_pipeline

        await handle_prefetch_model(mock_db, mock_audit, request, mock_send, mock_jobs)

    assert mock_send.call_count >= 4
    calls = [call[0][0] for call in mock_send.call_args_list]
    progress_events = [c for c in calls if isinstance(c, PrefetchModelProgress)]
    assert len(progress_events) >= 4
    assert progress_events[0].status == "starting"
    assert progress_events[0].kind == "diarization"


@pytest.mark.asyncio
async def test_prefetch_ner_emits_progress(mock_db, mock_audit, mock_jobs, mock_send):
    """Test that prefetch emits starting, loaded, done events for NER."""
    request = PrefetchModelRequest(request_id="test-req-4", job_id="test-job-4", kind="ner")

    with patch("stenopad.sidecar._prefetch.GLiNERDetector") as MockGLiNER:
        mock_instance = MockGLiNER.return_value

        async def fake_ensure_runtime(on_progress=None):
            if on_progress:
                on_progress({"status": "loading", "completed": None, "total": None, "file": None})
                on_progress({"status": "loaded", "completed": None, "total": None, "file": None})
            return MagicMock()

        mock_instance._ensure_runtime = fake_ensure_runtime

        await handle_prefetch_model(mock_db, mock_audit, request, mock_send, mock_jobs)

    assert mock_send.call_count >= 4
    calls = [call[0][0] for call in mock_send.call_args_list]
    progress_events = [c for c in calls if isinstance(c, PrefetchModelProgress)]
    assert len(progress_events) >= 4
    assert progress_events[0].status == "starting"
    assert progress_events[0].kind == "ner"


@pytest.mark.asyncio
async def test_prefetch_error_still_emits_done(mock_db, mock_audit, mock_jobs, mock_send):
    """Test that if prefetch fails, we still emit done status."""
    request = PrefetchModelRequest(request_id="test-req-5", job_id="test-job-5", kind="stt_whisper")

    with patch("stenopad.sidecar._prefetch.WhisperTranscriber") as MockWhisper:
        mock_instance = MockWhisper.return_value

        async def fake_ensure_runtime(on_progress=None):
            raise RuntimeError("Model download failed")

        mock_instance._ensure_runtime = fake_ensure_runtime

        await handle_prefetch_model(mock_db, mock_audit, request, mock_send, mock_jobs)

    # Should still emit starting + done
    calls = [call[0][0] for call in mock_send.call_args_list]
    progress_events = [c for c in calls if isinstance(c, PrefetchModelProgress)]
    assert len(progress_events) >= 2
    assert progress_events[0].status == "starting"
    assert progress_events[-1].status == "done"

    # Result should be ok=False
    result_events = [c for c in calls if isinstance(c, PrefetchModelResult)]
    assert len(result_events) == 1
    assert result_events[0].ok is False
    assert "RuntimeError" in result_events[0].message
