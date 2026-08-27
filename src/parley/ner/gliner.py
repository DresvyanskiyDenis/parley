"""GLiNER-based PERSON detection for EN + DE."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel

logger = logging.getLogger(__name__)


class Entity(BaseModel):
    """A detected named entity."""

    text: str
    start_char: int
    end_char: int
    label: str
    score: float = 1.0


class _GLiNERRuntime(Protocol):
    """Protocol for the GLiNER model runtime."""

    def predict_entities(
        self, text: str, labels: list[str], threshold: float = 0.5
    ) -> list[dict[str, Any]]: ...


class GLiNERMissingError(RuntimeError):
    """Raised when gliner package is not installed."""


class GLiNERDetector:
    """Wraps `gliner` for zero-shot PII detection (person + organization +
    location) over EN + DE. Backed by knowledgator/gliner-pii-base-v1.0 by
    default, which supports a broader PII label set than just `person`."""

    # Labels recognised by knowledgator/gliner-pii-base-v1.0. Kept narrow:
    # only entity types the anonymisation pipeline knows how to replace with
    # placeholders. Expand only if the pipeline learns matching placeholder
    # categories (see `AnonymizationPipeline._build_map`).
    LABELS: list[str] = ["person", "organization", "location"]

    def __init__(self, model_id: str, threshold: float = 0.5) -> None:
        self._model_id = model_id
        self._threshold = threshold
        self._runtime: _GLiNERRuntime | None = None

    async def detect_persons(self, text: str) -> list[Entity]:
        """Back-compat alias — returns only `person`-labelled entities.

        Existing call sites (and tests) still expect persons-only; new code
        should call `detect_pii` to also catch organizations and locations.
        """
        return [e for e in await self.detect_pii(text) if e.label == "person"]

    async def detect_pii(self, text: str) -> list[Entity]:
        """Detect persons, organizations, and locations in the text."""
        if not text.strip():
            return []
        runtime = await self._ensure_runtime()
        raw = await asyncio.to_thread(runtime.predict_entities, text, self.LABELS, self._threshold)
        accepted = {label.lower() for label in self.LABELS}
        return [
            Entity(
                text=item["text"],
                start_char=int(item["start"]),
                end_char=int(item["end"]),
                label=str(item["label"]).lower(),
                score=float(item.get("score", 1.0)),
            )
            for item in raw
            if str(item.get("label", "")).lower() in accepted
        ]

    async def _ensure_runtime(
        self, on_progress: Callable[[dict[str, Any]], None] | None = None
    ) -> _GLiNERRuntime:
        """Lazy-load the GLiNER model.

        Args:
            on_progress: Optional callback for download progress (dict with keys:
                completed, total, file, status).
        """
        if self._runtime is not None:
            if on_progress:
                on_progress(
                    {
                        "status": "resolved-from-cache",
                        "completed": None,
                        "total": None,
                        "file": None,
                    }
                )
            return self._runtime
        try:
            if on_progress:
                on_progress({"status": "loading", "completed": None, "total": None, "file": None})
            mod = await asyncio.to_thread(__import__, "gliner")
        except ImportError as e:  # pragma: no cover
            raise GLiNERMissingError(
                "gliner not installed; run `uv sync` and verify Apple Silicon wheel availability"
            ) from e
        GLiNER = mod.GLiNER
        self._runtime = await asyncio.to_thread(GLiNER.from_pretrained, self._model_id)
        if self._runtime is None:  # pragma: no cover - defensive
            raise GLiNERMissingError("gliner pipeline failed to load")
        if on_progress:
            on_progress({"status": "loaded", "completed": None, "total": None, "file": None})
        logger.info("GLiNER model %s loaded", self._model_id)
        return self._runtime
