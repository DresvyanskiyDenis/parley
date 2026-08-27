"""Prefetch handler — split out so isort doesn't churn handlers.py imports."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

from stenopad.audit.logger import AuditLogger
from stenopad.config.settings import get_settings
from stenopad.diarization import PyannoteDiarizer
from stenopad.models.messages import (
    OutgoingMessage,
    PrefetchModelProgress,
    PrefetchModelRequest,
    PrefetchModelResult,
)
from stenopad.hf_progress import expected_bytes, pyannote_cache_root, watching
from stenopad.llm.download import download_gguf
from stenopad.ner import GLiNERDetector
from stenopad.sidecar.jobs import JobManager
from stenopad.storage.db import Database
from stenopad.stt import ParakeetTranscriber, WhisperTranscriber

logger = logging.getLogger(__name__)

# pyannote/speaker-diarization-3.1 is a recipe: it pulls a segmentation model
# and an embedding model alongside itself, and none of them are named in
# settings. Listed here so the progress watcher counts all three.
_PYANNOTE_REPOS = (
    "pyannote/speaker-diarization-3.1",
    "pyannote/segmentation-3.0",
    "pyannote/wespeaker-voxceleb-resnet34-LM",
)


async def handle_prefetch_model(
    db: Database,
    audit: AuditLogger,
    request: PrefetchModelRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    """Force-load a model so the first real request is fast.

    Each kind warms one subsystem by triggering its `_ensure_*` method,
    which lazy-loads the model and populates the HuggingFace cache.
    Errors are surfaced via ok=False — the UI needs both outcomes as a
    terminal event, not as an exception.
    """
    settings = get_settings()
    kind = request.kind
    ok = True
    message = ""

    def on_progress(progress: dict[str, Any]) -> None:
        """Emit PrefetchModelProgress to the frontend."""
        asyncio.create_task(
            send(
                PrefetchModelProgress(
                    request_id=request.request_id,
                    job_id=request.job_id,
                    kind=kind,
                    completed=progress.get("completed"),
                    total=progress.get("total"),
                    file=progress.get("file"),
                    status=progress["status"],
                )
            )
        )

    # Emit start
    on_progress({"status": "starting"})

    loop = asyncio.get_running_loop()

    async def total_for(repo_id: str) -> int | None:
        """Repo size, off the event loop — it is a network round-trip."""
        return await loop.run_in_executor(None, expected_bytes, repo_id, None)

    try:
        if kind == "stt_whisper":
            t = WhisperTranscriber(model_id=settings.stt_model)
            async with watching(
                [settings.stt_model], on_progress, total=await total_for(settings.stt_model)
            ):
                await t._ensure_runtime(on_progress=on_progress)
        elif kind == "stt_parakeet":
            p = ParakeetTranscriber()
            async with watching(
                [settings.parakeet_model],
                on_progress,
                total=await total_for(settings.parakeet_model),
            ):
                await p._ensure_model(on_progress=on_progress)
        elif kind == "diarization":
            d = PyannoteDiarizer(
                model_id=settings.diarization_model, hf_token=settings.huggingface_token
            )
            # A diarisation pipeline pulls three repos, and only the top-level
            # one is named in settings — so bytes are reported, totals are not.
            async with watching(_PYANNOTE_REPOS, on_progress, cache_root=pyannote_cache_root()):
                await d._ensure_pipeline(on_progress=on_progress)
        elif kind == "llm":
            await download_gguf(
                settings.llm_gguf_repo, settings.llm_gguf_file, on_progress=on_progress
            )
        elif kind == "ner":
            n = GLiNERDetector(model_id=settings.ner_gliner_model)
            async with watching(
                [settings.ner_gliner_model],
                on_progress,
                total=await total_for(settings.ner_gliner_model),
            ):
                await n._ensure_runtime(on_progress=on_progress)
        else:
            raise ValueError(f"Unknown prefetch kind: {kind}")
    except Exception as exc:  # noqa: BLE001
        # exc_info: the message alone reaches the UI, but the *why* — which
        # call, which repo, which underlying error — only exists here.
        logger.warning("prefetch_model failed kind=%s err=%s", kind, exc, exc_info=True)
        ok = False
        message = f"{type(exc).__name__}: {exc}"

    # Emit done
    on_progress({"status": "done"})

    await send(
        PrefetchModelResult(
            job_id=request.job_id,
            request_id=request.request_id,
            kind=kind,
            ok=ok,
            message=message,
        )
    )
