from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from stenopad.stt.whisper import (
    TranscriptionError,
    WhisperTranscriber,
)


@pytest.fixture
def fake_audio(tmp_path: Path) -> Path:
    """Create a fake audio file."""
    audio_path = tmp_path / "test.wav"
    audio_path.write_text("fake audio data")
    return audio_path


@pytest.mark.asyncio
async def test_transcribe_success(fake_audio: Path, monkeypatch: pytest.MonkeyPatch):
    """Test successful transcription."""
    fake_result = {
        "text": "Hello world test",
        "language": "en",
        "segments": [
            {
                "words": [
                    {"word": "Hello", "start": 0.0, "end": 0.5},
                    {"word": "world", "start": 0.5, "end": 1.0},
                    {"word": "test", "start": 1.0, "end": 1.5},
                ]
            }
        ],
    }

    async def _fake_import(name: str):
        if name == "mlx_whisper":
            return type("MLXWhisper", (), {"transcribe": lambda *args, **kw: fake_result})()
        raise ImportError(f"{name} not found")

    monkeypatch.setattr(
        "asyncio.to_thread", lambda fn, *a, **kw: AsyncMock(return_value=fn(*a, **kw))()
    )

    transcriber = WhisperTranscriber(model_id="mlx-community/whisper-large-v3-turbo")
    transcriber._runtime = type("Runtime", (), {"transcribe": lambda *args, **kw: fake_result})()

    result = await transcriber.transcribe(fake_audio, language="en")

    assert result["transcript"] == "Hello world test"
    assert result["language"] == "en"
    assert len(result["words"]) == 3
    assert result["words"][0].text == "Hello"
    assert result["words"][0].start == 0.0
    assert result["words"][0].end == 0.5
    assert result["words"][2].text == "test"


@pytest.mark.asyncio
async def test_transcribe_file_not_found(tmp_path: Path):
    """Test transcription with non-existent file."""
    transcriber = WhisperTranscriber(model_id="test-model")
    missing_file = tmp_path / "missing.wav"

    with pytest.raises(FileNotFoundError, match="audio not found"):
        await transcriber.transcribe(missing_file, language="en")


@pytest.mark.asyncio
async def test_transcribe_invalid_language(fake_audio: Path):
    """Test transcription with unsupported language."""
    transcriber = WhisperTranscriber(model_id="test-model")

    with pytest.raises(ValueError, match="unsupported language"):
        await transcriber.transcribe(fake_audio, language="fr")


@pytest.mark.asyncio
async def test_transcribe_auto_language(fake_audio: Path, monkeypatch: pytest.MonkeyPatch):
    """Test transcription with auto language detection."""
    fake_result = {
        "text": "Hallo Welt",
        "language": "de",
        "segments": [{"words": [{"word": "Hallo", "start": 0.0, "end": 0.5}]}],
    }

    transcriber = WhisperTranscriber(model_id="test-model")
    transcriber._runtime = type("Runtime", (), {"transcribe": lambda *args, **kw: fake_result})()

    result = await transcriber.transcribe(fake_audio, language="auto")

    assert result["language"] == "de"
    assert result["transcript"] == "Hallo Welt"


@pytest.mark.asyncio
async def test_transcribe_with_vocab_boost(fake_audio: Path, monkeypatch: pytest.MonkeyPatch):
    """Test transcription with vocabulary boost."""
    fake_result = {"text": "ACME Corp", "language": "en", "segments": []}
    called_with: dict[str, Any] = {}

    def _fake_transcribe(*args, **kwargs):
        called_with.update(kwargs)
        return fake_result

    transcriber = WhisperTranscriber(model_id="test-model", vocab=["Contoso"])
    transcriber._runtime = type("Runtime", (), {"transcribe": _fake_transcribe})()

    await transcriber.transcribe(fake_audio, language="en", vocab_boost=["ACME", "Corp"])

    assert "initial_prompt" in called_with
    prompt = called_with["initial_prompt"]
    assert prompt is not None
    assert "Contoso" in prompt or "ACME" in prompt


@pytest.mark.asyncio
async def test_transcribe_with_progress_callback(fake_audio: Path, monkeypatch: pytest.MonkeyPatch):
    """Test transcription with progress callback."""
    fake_result = {"text": "test", "language": "en", "segments": []}
    progress_calls: list[tuple[float, str]] = []

    async def _on_progress(percent: float, status: str) -> None:
        progress_calls.append((percent, status))

    transcriber = WhisperTranscriber(model_id="test-model")
    transcriber._runtime = type("Runtime", (), {"transcribe": lambda *args, **kw: fake_result})()

    await transcriber.transcribe(fake_audio, language="en", on_progress=_on_progress)

    assert len(progress_calls) >= 2
    assert progress_calls[0] == (5.0, "loading")
    assert progress_calls[-1] == (95.0, "post-processing")


@pytest.mark.asyncio
async def test_transcribe_runtime_error(fake_audio: Path, monkeypatch: pytest.MonkeyPatch):
    """Test transcription failure."""

    def _fake_transcribe(*args, **kwargs):
        raise RuntimeError("Transcription failed")

    transcriber = WhisperTranscriber(model_id="test-model")
    transcriber._runtime = type("Runtime", (), {"transcribe": _fake_transcribe})()

    with pytest.raises(TranscriptionError, match="mlx_whisper transcription failed"):
        await transcriber.transcribe(fake_audio, language="en")


@pytest.mark.asyncio
async def test_extract_words_empty_segments():
    """Test word extraction from result with no segments."""
    result = {"text": "test", "language": "en", "segments": []}
    words = WhisperTranscriber._extract_words(result)
    assert words == []


@pytest.mark.asyncio
async def test_extract_words_malformed_data():
    """Test word extraction with missing fields."""
    result = {
        "segments": [
            {
                "words": [
                    {"word": "good", "start": 0.0, "end": 0.5},
                    {"word": "bad"},  # missing start/end
                    {"start": 1.0, "end": 1.5},  # missing word
                ]
            }
        ]
    }
    words = WhisperTranscriber._extract_words(result)
    assert len(words) == 1
    assert words[0].text == "good"


@pytest.mark.asyncio
async def test_extract_words_none_words_list():
    """Test word extraction when words is None."""
    result = {"segments": [{"words": None}]}
    words = WhisperTranscriber._extract_words(result)
    assert words == []


@pytest.mark.asyncio
async def test_model_id_property():
    transcriber = WhisperTranscriber(model_id="mlx-community/whisper-large-v3-turbo")
    assert transcriber.model_id == "mlx-community/whisper-large-v3-turbo"


@pytest.mark.asyncio
async def test_build_prompt_english():
    """Test prompt building for English."""
    prompt = WhisperTranscriber._build_prompt(["Contoso", "ACME"], "en")
    assert isinstance(prompt, str)


@pytest.mark.asyncio
async def test_build_prompt_german():
    """Test prompt building for German."""
    prompt = WhisperTranscriber._build_prompt(["Contoso", "München"], "de")
    assert isinstance(prompt, str)


@pytest.mark.asyncio
async def test_build_prompt_empty_vocab():
    """Test prompt building with empty vocabulary."""
    prompt = WhisperTranscriber._build_prompt([], "en")
    assert isinstance(prompt, str)
