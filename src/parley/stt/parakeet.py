from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Any, Protocol

from ..models.messages import Word
from .mlx_runner import run_mlx

logger = logging.getLogger(__name__)


class ParakeetModelMissingError(RuntimeError):
    """Raised when parakeet_mlx is not available."""


class ParakeetTranscriptionError(RuntimeError):
    """Raised when Parakeet transcription fails."""


class _AlignedToken(Protocol):
    """Protocol for parakeet_mlx.AlignedToken."""

    text: str
    start: float
    end: float
    confidence: float


class _AlignedResult(Protocol):
    """Protocol for parakeet_mlx.AlignedResult."""

    text: str
    tokens: list[_AlignedToken]


class _StreamingParakeet(Protocol):
    """Protocol for parakeet_mlx streaming context manager."""

    def add_audio(self, chunk: Any) -> None: ...

    @property
    def result(self) -> _AlignedResult: ...

    def __enter__(self) -> _StreamingParakeet: ...

    def __exit__(self, *args: Any) -> None: ...


class _ParakeetModel(Protocol):
    """Protocol for parakeet_mlx model."""

    def transcribe(self, audio_path: str, **kwargs: Any) -> _AlignedResult: ...

    def transcribe_stream(self, **kwargs: Any) -> _StreamingParakeet: ...

    @property
    def preprocessor_config(self) -> Any: ...


class _ParakeetModule(Protocol):
    """Protocol for parakeet_mlx module."""

    def from_pretrained(self, model_id: str) -> _ParakeetModel: ...

    def load_audio(self, audio_path: str, sample_rate: int) -> Any: ...


class ParakeetTranscriber:
    """Real parakeet-mlx wrapper. Loads model lazily."""

    def __init__(self, model_id: str = "mlx-community/parakeet-tdt-0.6b-v2") -> None:
        self._model_id = model_id
        self._model: _ParakeetModel | None = None
        self._module: _ParakeetModule | None = None

    @property
    def model_id(self) -> str:
        return self._model_id

    async def transcribe_file(self, audio_path: Path, language: str = "en") -> dict[str, Any]:
        """Final-quality pass over a complete .wav.

        Returns {"words": [...], "language": "..."} matching the Whisper output shape
        so callers are interchangeable.

        Args:
            audio_path: Path to WAV audio file.
            language: Target language (currently unused, Parakeet auto-detects).

        Returns:
            Dictionary with keys:
                - words: List of Word objects with timestamps
                - language: Language code (currently hardcoded to input)

        Raises:
            FileNotFoundError: If audio_path does not exist.
            ParakeetModelMissingError: If parakeet_mlx is not installed.
            ParakeetTranscriptionError: If transcription fails.
        """
        if not audio_path.exists():
            raise FileNotFoundError(f"audio not found: {audio_path}")

        model = await self._ensure_model()

        try:
            result = await run_mlx(model.transcribe, str(audio_path))
        except Exception as e:
            raise ParakeetTranscriptionError(f"parakeet transcription failed: {e}") from e

        words = self._extract_words(result)
        return {
            "words": words,
            "language": language,  # Parakeet doesn't return language, echo input
        }

    async def transcribe_stream(
        self,
        chunks: AsyncIterator[bytes],
        on_partial: Callable[[list[dict[str, Any]]], Awaitable[None]],
    ) -> dict[str, Any]:
        """Run streaming inference.

        Calls on_partial(words_so_far) every time new words are decoded.
        Returns the final word list at end of stream.

        Args:
            chunks: AsyncIterator of raw 16kHz mono int16 PCM frames.
            on_partial: Async callback called with list of word dicts whenever transcription updates.

        Returns:
            Dictionary with keys:
                - words: List of Word objects with final timestamps
                - language: Language code (hardcoded to "en")

        Raises:
            ParakeetModelMissingError: If parakeet_mlx is not installed.
            ParakeetTranscriptionError: If streaming transcription fails.
        """
        model = await self._ensure_model()
        module = await self._ensure_module()

        try:
            # Parakeet streaming is synchronous, so we run it in a thread
            result = await run_mlx(self._run_streaming_sync, model, module, chunks, on_partial)
        except Exception as e:
            raise ParakeetTranscriptionError(f"parakeet streaming failed: {e}") from e

        return result

    def _run_streaming_sync(
        self,
        model: _ParakeetModel,
        module: _ParakeetModule,
        chunks: AsyncIterator[bytes],
        on_partial: Callable[[list[dict[str, Any]]], Awaitable[None]],
    ) -> dict[str, Any]:
        """Synchronous streaming transcription runner.

        This runs in a thread pool to avoid blocking the event loop.
        """
        import numpy as np  # type: ignore[import-not-found, unused-ignore]

        words: list[Word] = []

        with model.transcribe_stream(context_size=(256, 256)) as streamer:
            # Consume chunks from the async iterator in a sync context
            # We need to bridge async iterator → sync iteration
            loop = asyncio.new_event_loop()

            async def _consume_chunks() -> None:
                nonlocal words
                async for pcm_bytes in chunks:
                    # Convert bytes to numpy array (int16 PCM)
                    audio_chunk = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
                    # Normalize to [-1, 1]
                    audio_chunk = audio_chunk / 32768.0

                    streamer.add_audio(audio_chunk)

                    # Get current result
                    result = streamer.result
                    words_interim = self._extract_words(result)

                    # Emit partial as list of dicts
                    words_dicts = [
                        {"text": w.text, "start": w.start, "end": w.end} for w in words_interim
                    ]
                    await on_partial(words_dicts)

                # After stream ends, capture final words
                final_result = streamer.result
                words = self._extract_words(final_result)

            loop.run_until_complete(_consume_chunks())
            loop.close()

        return {
            "words": words,
            "language": "en",
        }

    async def _ensure_model(
        self, on_progress: Callable[[dict[str, Any]], None] | None = None
    ) -> _ParakeetModel:
        """Lazy-load parakeet model.

        Args:
            on_progress: Optional callback for download progress (dict with keys:
                completed, total, file, status).
        """
        if self._model is None:
            module = await self._ensure_module()
            try:
                # parakeet_mlx.from_pretrained internally calls transformers.AutoModel,
                # which uses huggingface_hub.snapshot_download. To hook progress, we'd
                # need to patch transformers. For now, emit a simple load sequence.
                if on_progress:
                    on_progress(
                        {"status": "loading", "completed": None, "total": None, "file": None}
                    )
                self._model = await run_mlx(module.from_pretrained, self._model_id)
                if on_progress:
                    on_progress(
                        {"status": "loaded", "completed": None, "total": None, "file": None}
                    )
            except Exception as e:
                raise ParakeetModelMissingError(
                    f"failed to load parakeet model {self._model_id}: {e}"
                ) from e
        elif on_progress:
            on_progress(
                {"status": "resolved-from-cache", "completed": None, "total": None, "file": None}
            )
        return self._model

    async def _ensure_module(self) -> _ParakeetModule:
        """Lazy-load parakeet_mlx module."""
        if self._module is None:
            try:
                self._module = await run_mlx(__import__, "parakeet_mlx")
            except ImportError as e:
                raise ParakeetModelMissingError(
                    "parakeet_mlx not installed; run `uv sync --extra ml` on Apple Silicon"
                ) from e
        assert self._module is not None
        return self._module

    @staticmethod
    def _extract_words(result: _AlignedResult) -> list[Word]:
        """Extract Word objects from a parakeet result.

        Parakeet's tokenizer (SentencePiece) emits *subword* tokens. A new word
        boundary is marked by a leading space (or the ``▁`` SentencePiece glyph)
        on the next token, exactly as parakeet_mlx's own ``tokens_to_sentences``
        detects word breaks via ``" " in token.text``. Returning one ``Word``
        per subword causes the live-transcript preview to flash letter-by-letter
        as overlapping windows decide different BPE splits — see HANDOFF §5.3.

        This merges contiguous subword tokens into whole words: when a token's
        text starts with a word-boundary marker (space or ``▁``), it begins a
        new word; otherwise it appends to the previous one. ``start`` is taken
        from the first subword, ``end`` from the last.
        """
        words: list[Word] = []
        cur_parts: list[str] = []
        cur_start: float = 0.0
        cur_end: float = 0.0

        def _flush() -> None:
            if not cur_parts:
                return
            # Strip ASCII whitespace AND the SentencePiece word-marker glyph.
            text = "".join(cur_parts).replace("▁", "").strip()
            if text:
                words.append(Word(text=text, start=cur_start, end=cur_end))

        for token in result.tokens:
            raw = token.text
            if not raw or not raw.strip():
                # Pure whitespace token — closes the current word, contributes
                # no characters of its own.
                _flush()
                cur_parts = []
                continue

            starts_new_word = raw.startswith(" ") or raw.startswith("▁")
            if starts_new_word or not cur_parts:
                _flush()
                cur_parts = [raw]
                cur_start = float(token.start)
                cur_end = float(token.end)
            else:
                cur_parts.append(raw)
                cur_end = float(token.end)

        _flush()
        return words
