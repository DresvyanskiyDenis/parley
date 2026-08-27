from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Protocol

from ..models.messages import Word
from .mlx_runner import run_mlx

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[float, str], Awaitable[None]]


class ModelMissingError(RuntimeError):
    """Raised when mlx_whisper is not available."""


class TranscriptionError(RuntimeError):
    """Raised when transcription fails."""


class _MLXWhisperRuntime(Protocol):
    """Protocol for mlx_whisper module."""

    def transcribe(self, audio_path: str, **kw: Any) -> dict[str, Any]: ...


class WhisperTranscriber:
    """Real mlx-whisper wrapper. Loads model lazily."""

    def __init__(self, model_id: str, vocab: list[str] | None = None) -> None:
        self._model_id = model_id
        self._vocab = list(vocab or [])
        self._runtime: _MLXWhisperRuntime | None = None

    @property
    def model_id(self) -> str:
        return self._model_id

    async def transcribe(
        self,
        audio_path: Path,
        language: str = "auto",
        vocab_boost: list[str] | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> dict[str, Any]:
        """Transcribe audio file.

        Args:
            audio_path: Path to WAV audio file.
            language: Target language ("auto", "en", or "de").
            vocab_boost: Additional vocabulary terms to boost (merged with instance vocab).
            on_progress: Optional callback for progress updates (percent, status).

        Returns:
            Dictionary with keys:
                - transcript: Full text string
                - words: List of Word objects with timestamps
                - language: Detected or specified language code

        Raises:
            FileNotFoundError: If audio_path does not exist.
            ValueError: If language is not supported.
            ModelMissingError: If mlx_whisper is not installed.
            TranscriptionError: If transcription fails.
        """
        if not audio_path.exists():
            raise FileNotFoundError(f"audio not found: {audio_path}")

        if language not in {"auto", "en", "de"}:
            raise ValueError(f"unsupported language: {language!r} (expected 'auto', 'en' or 'de')")

        runtime = await self._ensure_runtime()
        prompt = self._build_prompt(vocab_boost or self._vocab, language)

        if on_progress:
            await on_progress(5.0, "loading")

        try:
            result = await run_mlx(
                runtime.transcribe,
                str(audio_path),
                path_or_hf_repo=self._model_id,
                initial_prompt=prompt or None,
                word_timestamps=True,
                language=None if language == "auto" else language,
            )
        except Exception as e:
            raise TranscriptionError(f"mlx_whisper transcription failed: {e}") from e

        if on_progress:
            await on_progress(95.0, "post-processing")

        words = self._extract_words(result)
        return {
            "transcript": result.get("text", ""),
            "words": words,
            "language": result.get("language", language),
        }

    async def _ensure_runtime(
        self, on_progress: Callable[[dict[str, Any]], None] | None = None
    ) -> _MLXWhisperRuntime:
        """Lazy-load mlx_whisper.

        Args:
            on_progress: Optional callback for download progress (dict with keys:
                completed, total, file, status).
        """
        if self._runtime is None:
            try:
                # mlx_whisper doesn't expose snapshot_download directly; it loads
                # models lazily on first transcribe(). We import the module here,
                # but to hook download progress, we'd need to patch transformers
                # internals. For now, emit a simple "loading" → "done" sequence.
                if on_progress:
                    on_progress(
                        {"status": "loading", "completed": None, "total": None, "file": None}
                    )
                mlx_whisper = await run_mlx(__import__, "mlx_whisper")
                if on_progress:
                    on_progress(
                        {"status": "loaded", "completed": None, "total": None, "file": None}
                    )
            except ImportError as e:  # pragma: no cover - env without mlx
                raise ModelMissingError(
                    "mlx_whisper not installed; run `uv sync` on Apple Silicon"
                ) from e
            self._runtime = mlx_whisper
        elif on_progress:
            # Runtime already loaded — emit a cache-resolved event
            on_progress(
                {"status": "resolved-from-cache", "completed": None, "total": None, "file": None}
            )
        return self._runtime

    @staticmethod
    def _build_prompt(vocab: list[str], language: str) -> str:
        """Build initial_prompt from vocabulary list."""
        from .vocab import build_initial_prompt

        return build_initial_prompt(vocab, language if language != "auto" else "en")

    @staticmethod
    def _extract_words(result: dict[str, Any]) -> list[Word]:
        """Extract Word objects from mlx_whisper result."""
        words: list[Word] = []
        for segment in result.get("segments", []):
            for w in segment.get("words", []) or []:
                if "word" not in w or "start" not in w or "end" not in w:
                    continue
                words.append(
                    Word(text=str(w["word"]).strip(), start=float(w["start"]), end=float(w["end"]))
                )
        return words
