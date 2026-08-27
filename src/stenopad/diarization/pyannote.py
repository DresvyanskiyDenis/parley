from __future__ import annotations

import asyncio
import importlib
import inspect
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Protocol

from ..models.messages import DiarSegment

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[float, str], Awaitable[None]]


class DiarizationModelMissingError(RuntimeError): ...


class DiarizationAuthError(RuntimeError): ...


class _PyannotePipeline(Protocol):
    def __call__(self, audio_path: str, hook: Any = None) -> Any: ...  # -> Annotation


_HF_PATCH_DONE = False


def _accepts_hook(pipeline: Any) -> bool:
    """Does this pipeline take a `hook=`? Test doubles and old versions do not."""
    try:
        return "hook" in inspect.signature(pipeline).parameters
    except (TypeError, ValueError):
        return False


def _patch_hf_hub_for_pyannote() -> None:
    """Translate `use_auth_token=` → `token=` in every pyannote.audio module
    that binds `hf_hub_download` at import time. huggingface_hub ≥1.0 dropped
    `use_auth_token`; pyannote 3.x still passes it on three code paths
    (core.pipeline, core.model, pipelines.speaker_verification). Idempotent.
    """
    global _HF_PATCH_DONE
    if _HF_PATCH_DONE:
        return

    def _make_shim(original: Any) -> Any:
        def _shim(*args: Any, **kwargs: Any) -> Any:
            if "use_auth_token" in kwargs and "token" not in kwargs:
                kwargs["token"] = kwargs.pop("use_auth_token")
            else:
                kwargs.pop("use_auth_token", None)
            return original(*args, **kwargs)

        return _shim

    patched_any = False
    for modname in (
        "pyannote.audio.core.pipeline",
        "pyannote.audio.core.model",
        "pyannote.audio.pipelines.speaker_verification",
    ):
        try:
            mod = importlib.import_module(modname)
        except ImportError:
            continue
        existing = getattr(mod, "hf_hub_download", None)
        if existing is not None:
            mod.hf_hub_download = _make_shim(existing)  # type: ignore[attr-defined]
            patched_any = True
    if patched_any:
        _HF_PATCH_DONE = True


class PyannoteDiarizer:
    def __init__(self, model_id: str, hf_token: str | None = None) -> None:
        self._model_id = model_id
        self._hf_token = hf_token
        self._pipeline: _PyannotePipeline | None = None

    @property
    def model_id(self) -> str:
        return self._model_id

    async def diarize(
        self,
        audio_path: Path,
        on_progress: ProgressCallback | None = None,
    ) -> list[DiarSegment]:
        if not audio_path.exists():
            raise FileNotFoundError(f"audio not found: {audio_path}")
        if on_progress:
            await on_progress(5.0, "loading-model")
        pipeline = await self._ensure_pipeline()
        if on_progress:
            await on_progress(20.0, "inference")
        annotation = await self._run_pipeline(pipeline, audio_path, on_progress)
        if on_progress:
            await on_progress(95.0, "post-processing")
        return self._annotation_to_segments(annotation)

    async def _ensure_pipeline(
        self, on_progress: Callable[[dict[str, Any]], None] | None = None
    ) -> _PyannotePipeline:
        if self._pipeline is not None:
            if on_progress:
                on_progress(
                    {
                        "status": "resolved-from-cache",
                        "completed": None,
                        "total": None,
                        "file": None,
                    }
                )
            return self._pipeline
        try:
            # __import__("pyannote.audio") returns the parent 'pyannote' module
            # (no fromlist), so pyannote_audio.Pipeline is undefined and surfaces as
            # `AttributeError: module 'pyannote' has no attribute 'Pipeline'`.
            # importlib.import_module returns the leaf submodule.
            if on_progress:
                on_progress({"status": "loading", "completed": None, "total": None, "file": None})
            pyannote_audio = await asyncio.to_thread(importlib.import_module, "pyannote.audio")
        except ImportError as e:  # pragma: no cover
            raise DiarizationModelMissingError(
                "pyannote.audio not installed; run `uv sync` and accept HF terms"
            ) from e
        Pipeline = pyannote_audio.Pipeline
        # pyannote.audio 3.4 forwards `use_auth_token` to `hf_hub_download`, but
        # huggingface_hub ≥1.0 dropped that kwarg (renamed to `token`). Patch
        # every pyannote module that binds it so the public API stays unchanged.
        # Pyannote's default cache_dir already resolves via PYANNOTE_CACHE, which
        # `server._wire_bundled_hf_cache` points at the vendored bundle, so we
        # don't need to override cache_dir here.
        await asyncio.to_thread(_patch_hf_hub_for_pyannote)
        try:
            self._pipeline = await asyncio.to_thread(
                Pipeline.from_pretrained, self._model_id, use_auth_token=self._hf_token
            )
            if on_progress:
                on_progress({"status": "loaded", "completed": None, "total": None, "file": None})
        except Exception as e:  # pragma: no cover - real auth not exercised in unit tests
            if "401" in str(e) or "gated" in str(e).lower():
                raise DiarizationAuthError(
                    "pyannote model is HF-gated; set HUGGINGFACE_TOKEN and accept terms at "
                    "huggingface.co/pyannote/speaker-diarization-3.1"
                ) from e
            raise
        if self._pipeline is None:
            raise DiarizationModelMissingError("pyannote pipeline failed to load")
        await asyncio.to_thread(self._place_on_device, self._pipeline)
        return self._pipeline

    @staticmethod
    def _place_on_device(pipeline: Any) -> None:
        """Put the pipeline on the GPU if this machine has one.

        pyannote loads on the CPU and stays there unless told otherwise, which
        is why an eight-minute recording took eleven minutes to diarise. On the
        same 120 s clip: CPU 169.6 s, MPS 45.8 s, identical 39 segments.

        Not every pyannote op has an MPS kernel, so a refusal falls back to the
        CPU — slow beats broken.
        """
        try:
            import torch
        except ImportError:  # pragma: no cover - torch ships with pyannote
            return
        if not (hasattr(pipeline, "to") and torch.backends.mps.is_available()):
            return
        try:
            pipeline.to(torch.device("mps"))
        except Exception:
            logger.warning("MPS refused the diarisation pipeline; staying on CPU", exc_info=True)
            pipeline.to(torch.device("cpu"))

    async def _run_pipeline(
        self,
        pipeline: _PyannotePipeline,
        audio_path: Path,
        on_progress: ProgressCallback | None,
    ) -> Any:
        """Run inference, forwarding pyannote's own step counter as progress.

        Without this the UI jumps 20 -> 95 and sits there for minutes, which
        reads as a hang. pyannote's hook reports (completed, total) per step;
        we map it onto 20-95 and only forward whole-percent changes, because
        each one crosses a thread boundary into the event loop.
        """
        if not (on_progress and _accepts_hook(pipeline)):
            return await asyncio.to_thread(pipeline, str(audio_path))

        loop = asyncio.get_running_loop()
        last = 20.0

        async def report(percent: float, step: str) -> None:
            await on_progress(percent, step)

        def hook(
            step: str,
            _artifact: Any = None,
            *,
            total: int | None = None,
            completed: int | None = None,
            **_: Any,
        ) -> None:
            nonlocal last
            if not total or completed is None:
                return
            percent = 20.0 + 75.0 * (completed / total)
            if percent - last < 1.0:
                return
            last = percent
            asyncio.run_coroutine_threadsafe(report(percent, step), loop)

        return await asyncio.to_thread(pipeline, str(audio_path), hook=hook)

    @staticmethod
    def _annotation_to_segments(annotation: Any) -> list[DiarSegment]:
        out: list[DiarSegment] = []
        for turn, _, speaker in annotation.itertracks(yield_label=True):
            out.append(
                DiarSegment(start=float(turn.start), end=float(turn.end), speaker_id=str(speaker))
            )
        out.sort(key=lambda s: s.start)
        return out
