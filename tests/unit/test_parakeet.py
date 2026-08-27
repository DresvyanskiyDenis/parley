from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, Mock, patch

import pytest

from stenopad.stt.parakeet import (
    ParakeetModelMissingError,
    ParakeetTranscriber,
    ParakeetTranscriptionError,
)


@pytest.fixture
def mock_parakeet_module():
    """Mock parakeet_mlx module."""
    module = MagicMock()

    # Mock AlignedToken
    def make_token(text: str, start: float, end: float, confidence: float = 0.95):
        token = MagicMock()
        token.text = text
        token.start = start
        token.end = end
        token.confidence = confidence
        return token

    # Mock AlignedResult
    def make_result(tokens: list[Any], text: str = ""):
        result = MagicMock()
        result.tokens = tokens
        result.text = text
        return result

    # Mock ParakeetModel
    def make_model():
        model = MagicMock()
        model.preprocessor_config = MagicMock()
        model.preprocessor_config.sample_rate = 16000
        return model

    module.from_pretrained = Mock(side_effect=lambda model_id: make_model())
    module.make_token = make_token
    module.make_result = make_result

    return module


@pytest.mark.asyncio
async def test_transcribe_file_success(tmp_path: Path, mock_parakeet_module: Any):
    """Test successful file transcription."""
    audio_file = tmp_path / "test.wav"
    audio_file.write_text("fake audio")

    # Mock tokens — Parakeet's tokenizer marks word boundaries with a leading
    # space on the first subword of each word (SentencePiece convention).
    tokens = [
        mock_parakeet_module.make_token(" Hello", 0.0, 0.5),
        mock_parakeet_module.make_token(" world", 0.5, 1.0),
    ]
    mock_result = mock_parakeet_module.make_result(tokens, "Hello world")

    with patch("stenopad.stt.parakeet.run_mlx") as mock_to_thread:
        # First call loads the module, second loads the model, third transcribes
        mock_to_thread.side_effect = [
            mock_parakeet_module,  # __import__
            mock_parakeet_module.from_pretrained("test-model"),  # from_pretrained
            mock_result,  # transcribe
        ]

        transcriber = ParakeetTranscriber(model_id="test-model")
        result = await transcriber.transcribe_file(audio_file, language="en")

    assert "words" in result
    assert "language" in result
    assert len(result["words"]) == 2
    assert result["words"][0].text == "Hello"
    assert result["words"][0].start == 0.0
    assert result["words"][0].end == 0.5
    assert result["words"][1].text == "world"
    assert result["language"] == "en"


@pytest.mark.asyncio
async def test_transcribe_file_not_found():
    """Test transcription with missing file."""
    transcriber = ParakeetTranscriber()
    with pytest.raises(FileNotFoundError, match="audio not found"):
        await transcriber.transcribe_file(Path("/nonexistent.wav"))


@pytest.mark.asyncio
async def test_transcribe_file_model_missing():
    """Test transcription when parakeet_mlx is not installed."""
    with patch("stenopad.stt.parakeet.run_mlx") as mock_to_thread:
        mock_to_thread.side_effect = ImportError("No module named 'parakeet_mlx'")

        transcriber = ParakeetTranscriber()
        with pytest.raises(ParakeetModelMissingError, match="parakeet_mlx not installed"):
            await transcriber.transcribe_file(Path(__file__))


@pytest.mark.asyncio
async def test_transcribe_file_error(tmp_path: Path, mock_parakeet_module: Any):
    """Test transcription failure."""
    audio_file = tmp_path / "test.wav"
    audio_file.write_text("fake audio")

    with patch("stenopad.stt.parakeet.run_mlx") as mock_to_thread:
        mock_to_thread.side_effect = [
            mock_parakeet_module,  # __import__
            mock_parakeet_module.from_pretrained("test-model"),  # from_pretrained
            RuntimeError("transcription failed"),  # transcribe
        ]

        transcriber = ParakeetTranscriber()
        with pytest.raises(ParakeetTranscriptionError, match="parakeet transcription failed"):
            await transcriber.transcribe_file(audio_file)


@pytest.mark.skip(reason="Streaming test requires complex async mock setup")
async def test_transcribe_stream_success():
    """Test successful streaming transcription."""
    pass


@pytest.mark.skip(reason="Streaming test requires complex async mock setup")
async def test_transcribe_stream_empty():
    """Test streaming with empty input."""
    pass


@pytest.mark.asyncio
async def test_extract_words_filters_empty():
    """Test that _extract_words filters out empty tokens."""
    # Mock result with empty token
    mock_result = MagicMock()
    mock_result.tokens = [
        MagicMock(text="  ", start=0.0, end=0.1),  # Empty after strip
        MagicMock(text=" Hello", start=0.1, end=0.5),
    ]

    words = ParakeetTranscriber._extract_words(mock_result)

    assert len(words) == 1
    assert words[0].text == "Hello"


def test_extract_words_merges_sentencepiece_subwords():
    """Subwords whose text starts without a leading space glue onto the
    previous word — fixes HANDOFF §5.3 letter-flashing during live preview."""
    mock_result = MagicMock()
    mock_result.tokens = [
        MagicMock(text=" He", start=0.00, end=0.12),
        MagicMock(text="llo", start=0.12, end=0.30),
        MagicMock(text=" world", start=0.31, end=0.60),
    ]

    words = ParakeetTranscriber._extract_words(mock_result)

    assert [w.text for w in words] == ["Hello", "world"]
    assert words[0].start == pytest.approx(0.00)
    assert words[0].end == pytest.approx(0.30)
    assert words[1].start == pytest.approx(0.31)
    assert words[1].end == pytest.approx(0.60)


def test_extract_words_accepts_sentencepiece_underscore_marker():
    """Some Parakeet checkpoints emit the SentencePiece ``▁`` glyph instead
    of a literal space as the word-boundary marker."""
    mock_result = MagicMock()
    mock_result.tokens = [
        MagicMock(text="▁Al", start=0.00, end=0.20),
        MagicMock(text="ice", start=0.20, end=0.40),
        MagicMock(text="▁Smith", start=0.41, end=0.70),
    ]

    words = ParakeetTranscriber._extract_words(mock_result)

    assert [w.text for w in words] == ["Alice", "Smith"]


def test_extract_words_first_token_without_space_still_emits():
    """A first token without any leading-space marker is still a valid word
    (some tokenizers omit the leading space on the very first token)."""
    mock_result = MagicMock()
    mock_result.tokens = [
        MagicMock(text="Hello", start=0.00, end=0.30),
        MagicMock(text=" world", start=0.31, end=0.60),
    ]

    words = ParakeetTranscriber._extract_words(mock_result)

    assert [w.text for w in words] == ["Hello", "world"]
