from __future__ import annotations

import asyncio
import datetime as _dt
import json
import logging
import uuid
import wave
from pathlib import Path
from collections.abc import AsyncIterator
from typing import Any, Callable

from stenopad.audit.logger import AuditLogger
from stenopad.config.settings import Settings, get_settings
from stenopad.llm import active_base_url
from stenopad.diarization import (
    DiarizationAuthError,
    DiarizationModelMissingError,
    PyannoteDiarizer,
    align_words_to_segments,
)
from stenopad.models.messages import (
    AlignComplete,
    AlignRequest,
    AnonymizeComplete,
    AnonymizeRequest,
    AuditEntry,
    AuditList,
    AuditQueryRequest,
    CancelAck,
    CancelRequest,
    CreateMeetingRequest,
    DeleteMeetingRequest,
    DeleteTemplateRequest,
    DiarizeComplete,
    DiarizeRequest,
    ErrorEvent,
    ExportComplete,
    ExportRequest,
    GetMeetingRequest,
    GetTemplateRequest,
    ListMeetingsRequest,
    ListModelsRequest,
    ListTemplatesRequest,
    MeetingCreated,
    MeetingDeleted,
    MeetingDetail,
    MeetingInfo,
    MeetingsList,
    ModelInfo,
    ModelInstalledRequest,
    ModelsList,
    OllamaListModelsRequest,
    OllamaListModelsResponse,
    OllamaPullComplete,
    OllamaPullProgress,
    OllamaPullRequest,
    OutgoingMessage,
    Ping,
    Pong,
    Progress,
    ResetTemplatesRequest,
    SaveTemplateRequest,
    SearchHit,
    SearchRequest,
    SearchResults,
    SpeakerInfo,
    SummarizeComplete,
    SummarizeRequest,
    TemplateDeleted,
    TemplateDetail,
    TemplatesList,
    TemplatesReset,
    TemplatesSaved,
    TokenStream,
    TranscribeComplete,
    TranscribeRequest,
    TranscribeStreamChunk,
    TranscribeStreamComplete,
    TranscribeStreamPartial,
    TranscribeStreamStart,
    TranscribeStreamStop,
    TranscribeWindowRequest,
    TranscribeWindowResult,
    UpdateSettingsRequest,
    UpdateSpeakerLabelComplete,
    UpdateSpeakerLabelRequest,
    UpdateTranscriptWordComplete,
    UpdateTranscriptWordRequest,
    Word,
)
from stenopad.ner import (
    AnonymizationPipeline,
    GLiNERDetector,
    GLiNERMissingError,
    LLMVerifier,
)
from stenopad.sidecar.jobs import JobManager
from stenopad.storage.db import Database
from stenopad.stt import (
    ModelMissingError,
    ParakeetModelMissingError,
    ParakeetTranscriber,
    ParakeetTranscriptionError,
    WhisperTranscriber,
)
from stenopad.summarize import (
    GenerateParams,
    SummarizerModelMissing,
    get_backend,
)
from stenopad.templates import TemplateManager

logger = logging.getLogger(__name__)

_SETTINGS = Settings()


def _now_iso() -> str:
    return _dt.datetime.now(tz=_dt.timezone.utc).isoformat()


async def _send_error(
    send: Callable[[OutgoingMessage], Any],
    job_id: str | None,
    code: str,
    message: str,
    **details: Any,
) -> None:
    await send(ErrorEvent(job_id=job_id, error_code=code, message=message, details=dict(details)))


async def handle_ping(
    db: Database,
    audit: AuditLogger,
    request: Ping,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    await send(Pong(job_id=request.job_id))


async def handle_transcribe(
    db: Database,
    audit: AuditLogger,
    request: TranscribeRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    job_id = request.job_id or str(uuid.uuid4())
    cancel_event = jobs.create(job_id)

    async def on_progress(percent: float, phase: str) -> None:
        if cancel_event.is_set():
            return
        await send(Progress(job_id=job_id, percent=percent, message=phase))

    try:
        if request.stt_backend == "parakeet":
            transcriber_p = ParakeetTranscriber(model_id=get_settings().parakeet_model)
            result = await transcriber_p.transcribe_file(
                audio_path=Path(request.audio_path),
                language=request.language or "en",
            )
        else:
            transcriber_w = WhisperTranscriber(
                model_id=get_settings().stt_model,
                vocab=request.vocab_boost or get_settings().vocab_boost,
            )
            result = await transcriber_w.transcribe(
                audio_path=Path(request.audio_path),
                language=request.language or "auto",
                vocab_boost=request.vocab_boost,
                on_progress=on_progress,
            )
        words = result["words"]
        # Persist transcript so the Library can show it after the meeting.
        # Skip if no meeting_id (one-shot transcribe outside a meeting context).
        # Skip if anonymise=True: the follow-up handle_anonymize will persist
        # the redacted version, ensuring raw text never lands in a separate row.
        if request.meeting_id and not request.anonymise:
            try:
                content_text = " ".join(w.text for w in words)
                words_dicts = [w.model_dump() for w in words]
                model_id_used = (
                    get_settings().parakeet_model
                    if request.stt_backend == "parakeet"
                    else get_settings().stt_model
                )
                await db.create_transcript(
                    transcript_id=str(uuid.uuid4()),
                    meeting_id=request.meeting_id,
                    content=content_text,
                    language=result.get("language") or request.language,
                    model_id=model_id_used,
                    words_json=json.dumps(words_dicts),
                )
            except Exception:
                logger.exception("transcript persistence failed (non-fatal)")

        await send(
            TranscribeComplete(
                job_id=job_id,
                words=words,
            )
        )
        await audit.log(
            "transcribe",
            request.meeting_id,
            {
                "audio_path": request.audio_path,
                "language": result.get("language"),
                "backend": request.stt_backend,
            },
        )
    except FileNotFoundError as e:
        await _send_error(send, job_id, "AUDIO_NOT_FOUND", str(e))
    except (ModelMissingError, ParakeetModelMissingError) as e:
        await _send_error(send, job_id, "MODEL_NOT_FOUND", str(e))
    except ParakeetTranscriptionError as e:
        await _send_error(send, job_id, "TRANSCRIPTION_FAILED", str(e))
    except Exception as e:  # noqa: BLE001
        logger.exception("transcribe failed")
        await _send_error(send, job_id, "INTERNAL_ERROR", str(e))
    finally:
        jobs.remove(job_id)


async def handle_diarize(
    db: Database,
    audit: AuditLogger,
    request: DiarizeRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    job_id = request.job_id or str(uuid.uuid4())
    cancel_event = jobs.create(job_id)

    async def on_progress(percent: float, phase: str) -> None:
        if cancel_event.is_set():
            return
        await send(Progress(job_id=job_id, percent=percent, message=phase))

    try:
        diarizer = PyannoteDiarizer(
            model_id=get_settings().diarization_model, hf_token=get_settings().huggingface_token
        )
        segments = await diarizer.diarize(Path(request.audio_path), on_progress=on_progress)
        await send(DiarizeComplete(job_id=job_id, segments=segments))
        await audit.log("diarize", request.meeting_id, {"audio_path": request.audio_path})
    except FileNotFoundError as e:
        await _send_error(send, job_id, "AUDIO_NOT_FOUND", str(e))
    except DiarizationAuthError as e:
        await _send_error(send, job_id, "AUTH_REQUIRED", str(e))
    except DiarizationModelMissingError as e:
        await _send_error(send, job_id, "MODEL_NOT_FOUND", str(e))
    except Exception as e:  # noqa: BLE001
        logger.exception("diarize failed")
        await _send_error(send, job_id, "INTERNAL_ERROR", str(e))
    finally:
        jobs.remove(job_id)


async def handle_align(
    db: Database,
    audit: AuditLogger,
    request: AlignRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    aligned = list(align_words_to_segments(request.words, request.segments))

    # Persist when a meeting_id is supplied. The auto-pipeline only sets it on
    # the no-anonymise path; when anonymise follows, handle_anonymize persists
    # the redacted version and align stays ephemeral so raw text never lands
    # on disk in a separate row.
    if request.meeting_id:
        try:
            words_dicts = [w.model_dump() for w in aligned]
            content_text = " ".join(w.text for w in aligned)
            existing = await db.get_transcript(request.meeting_id)
            if existing:
                await db.update_transcript(
                    request.meeting_id,
                    content=content_text,
                    words_json=json.dumps(words_dicts),
                )
            else:
                await db.create_transcript(
                    transcript_id=str(uuid.uuid4()),
                    meeting_id=request.meeting_id,
                    content=content_text,
                    language=None,
                    model_id=None,
                    words_json=json.dumps(words_dicts),
                )
            seen_speakers: set[str] = set()
            for seg in request.segments:
                if seg.speaker_id in seen_speakers:
                    continue
                seen_speakers.add(seg.speaker_id)
                await db.upsert_speaker(
                    speaker_id=seg.speaker_id,
                    meeting_id=request.meeting_id,
                    label=None,
                )
        except Exception:
            logger.exception("align persistence failed (non-fatal)")

    await send(AlignComplete(job_id=request.job_id, words=aligned))


def _render_prompt(system_prompt: str, transcript: str, language: str) -> str:
    return system_prompt.replace("{{transcript}}", transcript).replace("{{language}}", language)


def _transcript_text(words: list[Word]) -> str:
    return " ".join(w.text for w in words)


async def handle_summarize(
    db: Database,
    audit: AuditLogger,
    request: SummarizeRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    job_id = request.job_id or str(uuid.uuid4())
    cancel_event = jobs.create(job_id)

    try:
        manager = TemplateManager(db)
        await manager.seed_builtins_if_empty()
        template = await manager.get(request.template_id)
        if not template:
            await _send_error(
                send, job_id, "TEMPLATE_NOT_FOUND", f"Template not found: {request.template_id}"
            )
            return

        # Pick backend (Ollama default, mlx_lm pluggable) and model id
        backend_name = template.backend or get_settings().llm_backend
        backend_kwargs: dict[str, Any] = {}
        if backend_name == "ollama":
            backend_kwargs["host"] = get_settings().ollama_host
        elif backend_name == "openai_compat":
            backend_kwargs["host"] = active_base_url(get_settings().openai_base_url)
            backend_kwargs["api_key"] = get_settings().openai_api_key
        backend = get_backend(backend_name, **backend_kwargs)
        model_id = request.model_id or template.model_id or get_settings().default_small_model

        prompt = _render_prompt(template.system_prompt, request.text, request.language or "en")
        params = GenerateParams(temperature=0.7, max_tokens=2048)

        full = ""
        async for token in backend.generate_stream(model_id, prompt, params):
            if cancel_event.is_set():
                return
            await send(TokenStream(job_id=job_id, token=token))
            full += token

        summary_text = full.strip()
        # Persist summary so the Library can show it after the meeting.
        if request.meeting_id:
            try:
                await db.create_summary(
                    summary_id=str(uuid.uuid4()),
                    meeting_id=request.meeting_id,
                    template_id=request.template_id,
                    content=summary_text,
                    model_id=model_id,
                    backend=backend.name,
                )
            except Exception:
                logger.exception("summary persistence failed (non-fatal)")

        await send(
            SummarizeComplete(
                job_id=job_id,
                summary=summary_text,
                prompt_used=prompt,
                model_used=model_id,
                backend=backend.name,
                generated_at=_now_iso(),
            )
        )
        await audit.log(
            "summarize",
            request.meeting_id,
            {
                "template_id": request.template_id,
                "model": model_id,
                "backend": backend.name,
            },
        )
    except SummarizerModelMissing as e:
        await _send_error(send, job_id, "MODEL_NOT_FOUND", str(e))
    except Exception as e:  # noqa: BLE001
        logger.exception("summarize failed")
        await _send_error(send, job_id, "INTERNAL_ERROR", str(e))
    finally:
        jobs.remove(job_id)


async def handle_anonymize(
    db: Database,
    audit: AuditLogger,
    request: AnonymizeRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    try:
        detector = GLiNERDetector(get_settings().ner_gliner_model)
        verifier: LLMVerifier | None = None
        try:
            backend_kwargs: dict[str, Any] = {}
            if get_settings().llm_backend == "ollama":
                backend_kwargs["host"] = get_settings().ollama_host
            elif get_settings().llm_backend == "openai_compat":
                backend_kwargs["host"] = active_base_url(get_settings().openai_base_url)
                backend_kwargs["api_key"] = get_settings().openai_api_key
            backend = get_backend(get_settings().llm_backend, **backend_kwargs)
            verifier = LLMVerifier(backend, get_settings().default_small_model)
        except Exception:  # noqa: BLE001 - verifier is optional
            verifier = None

        pipeline = AnonymizationPipeline(detector, verifier)
        result = await pipeline.anonymize(request.words, request.speakers)  # type: ignore[arg-type]

        # Persist redacted transcript when targeting a meeting. We INSERT if no
        # transcript exists yet (transcribe skipped it because anonymise=True),
        # otherwise UPDATE in place so raw text never lingers on disk.
        # Privacy-critical: the is_anonymised flag must be set ONLY after the
        # redacted transcript is successfully persisted. A True flag with raw text
        # on disk would mislead the user into thinking the data is safe to share.
        if request.meeting_id:
            # model_dump() preserves .speaker — naive {text,start,end} would
            # silently strip the diarisation label and the Library would
            # show a single speaker bubble.
            words_dicts = [w.model_dump() for w in result.redacted_words]

            # Upsert the seeded speakers so the Library's Speakers list is
            # populated even on the anonymise-following path (align skipped
            # its own persist when anonymise was on). Speaker upsert is
            # cosmetic (Library UI only), so we swallow exceptions here.
            if request.speakers:
                for sp in request.speakers:
                    sp_id = sp.get("id")
                    if not sp_id:
                        continue
                    try:
                        await db.upsert_speaker(
                            speaker_id=sp_id,
                            meeting_id=request.meeting_id,
                            label=sp.get("label"),
                        )
                    except Exception:
                        logger.exception("speaker upsert failed (non-fatal, cosmetic only)")

            # Transcript persist and flag-set: fail-loud. Do NOT swallow exceptions.
            existing = await db.get_transcript(request.meeting_id)
            if existing:
                await db.update_transcript(
                    request.meeting_id,
                    content=result.redacted_text,
                    words_json=json.dumps(words_dicts),
                )
            else:
                await db.create_transcript(
                    transcript_id=str(uuid.uuid4()),
                    meeting_id=request.meeting_id,
                    content=result.redacted_text,
                    language=request.language,
                    model_id=request.model_id,
                    words_json=json.dumps(words_dicts),
                )

            # Only set the flag after the redacted transcript is on disk.
            if result.redaction_map:
                await db.set_meeting_anonymised(request.meeting_id, True)

        await send(
            AnonymizeComplete(
                job_id=request.job_id,
                text=result.redacted_text,
                mapping=result.redaction_map,
            )
        )
        await audit.log(
            "anonymize",
            request.meeting_id,
            {"redacted_count": len(result.redaction_map)},
        )
    except GLiNERMissingError as e:
        await _send_error(send, request.job_id, "MODEL_NOT_FOUND", str(e))
    except Exception as e:  # noqa: BLE001
        logger.exception("anonymize failed")
        await _send_error(send, request.job_id, "ANONYMIZATION_FAILED", str(e))


async def handle_list_templates(
    db: Database,
    audit: AuditLogger,
    request: ListTemplatesRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    manager = TemplateManager(db)
    await manager.seed_builtins_if_empty()
    templates = await manager.list()
    await send(TemplatesList(job_id=request.job_id, templates=templates))


async def handle_get_template(
    db: Database,
    audit: AuditLogger,
    request: GetTemplateRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    manager = TemplateManager(db)
    template = await manager.get(request.template_id)
    if not template:
        await _send_error(
            send,
            request.job_id,
            "TEMPLATE_NOT_FOUND",
            f"Template not found: {request.template_id}",
        )
        return
    await send(TemplateDetail(job_id=request.job_id, template=template))


async def handle_save_template(
    db: Database,
    audit: AuditLogger,
    request: SaveTemplateRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    manager = TemplateManager(db)
    await manager.save(request.template)
    await send(TemplatesSaved(job_id=request.job_id, template_id=request.template.id))
    await audit.log("save_template", None, {"template_id": request.template.id})


async def handle_delete_template(
    db: Database,
    audit: AuditLogger,
    request: DeleteTemplateRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    import sqlite3

    from stenopad.templates import TemplateProtected

    manager = TemplateManager(db)
    try:
        await manager.delete(request.template_id)
    except TemplateProtected as e:
        await _send_error(send, request.job_id, "TEMPLATE_PROTECTED", str(e))
        return
    except sqlite3.IntegrityError as e:
        if "FOREIGN KEY constraint failed" in str(e):
            await _send_error(
                send,
                request.job_id,
                "TEMPLATE_IN_USE",
                "Cannot delete template: it is still referenced by one or more summaries.",
            )
        else:
            await _send_error(send, request.job_id, "DATABASE_ERROR", str(e))
        return
    await send(TemplateDeleted(job_id=request.job_id, template_id=request.template_id))
    await audit.log("delete_template", None, {"template_id": request.template_id})


async def handle_reset_templates(
    db: Database,
    audit: AuditLogger,
    request: ResetTemplatesRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    manager = TemplateManager(db)
    count = await manager.reset_builtins()
    await send(TemplatesReset(job_id=request.job_id, count=count))
    await audit.log("reset_templates", None, {"count": count})


async def handle_list_models(
    db: Database,
    audit: AuditLogger,
    request: ListModelsRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    models = [
        ModelInfo(
            id="mlx-community/whisper-large-v3-turbo",
            type="stt",
            name="Whisper Large V3 Turbo",
            backend="mlx",
            size_mb=1550,
        ),
        ModelInfo(
            id="pyannote/speaker-diarization-3.1",
            type="diarization",
            name="Pyannote 3.1",
            backend="pyannote",
            size_mb=1000,
        ),
        ModelInfo(
            id="qwen3.5:9b",
            type="llm",
            name="Qwen 3.5 9B",
            backend="ollama",
            size_mb=6200,
        ),
        ModelInfo(
            id="qwen3.5:27b",
            type="llm",
            name="Qwen 3.5 27B",
            backend="ollama",
            size_mb=18500,
        ),
        ModelInfo(
            id="knowledgator/gliner-pii-base-v1.0",
            type="ner",
            name="GLiNER PII Base v1.0",
            backend="gliner",
            size_mb=330,
        ),
    ]
    await send(ModelsList(job_id=request.job_id, models=models))


async def handle_cancel(
    db: Database,
    audit: AuditLogger,
    request: CancelRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    cancelled = jobs.cancel(request.job_id)
    await send(CancelAck(job_id=request.job_id, cancelled=cancelled))


async def handle_list_meetings(
    db: Database,
    audit: AuditLogger,
    request: ListMeetingsRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    meetings_data = await db.list_meetings(request.limit, request.offset)
    total = await db.count_meetings()
    meetings: list[MeetingInfo] = []
    for m in meetings_data:
        summaries = await db.list_summaries(m["meeting_id"])
        meetings.append(
            MeetingInfo(
                meeting_id=m["meeting_id"],
                title=m["title"],
                created_at=m["created_at"],
                duration_seconds=m["duration_seconds"],
                is_anonymised=bool(m.get("is_anonymised") or 0),
                has_summary=len(summaries) > 0,
            )
        )
    await send(MeetingsList(job_id=request.job_id, meetings=meetings, total=total))


async def handle_get_meeting(
    db: Database,
    audit: AuditLogger,
    request: GetMeetingRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    meeting_data = await db.get_meeting(request.meeting_id)
    if not meeting_data:
        await _send_error(
            send, request.job_id, "MEETING_NOT_FOUND", f"Meeting not found: {request.meeting_id}"
        )
        return

    summaries_for_flag = await db.list_summaries(request.meeting_id)
    meeting = MeetingInfo(
        meeting_id=meeting_data["meeting_id"],
        title=meeting_data["title"],
        created_at=meeting_data["created_at"],
        duration_seconds=meeting_data["duration_seconds"],
        is_anonymised=bool(meeting_data.get("is_anonymised") or 0),
        has_summary=len(summaries_for_flag) > 0,
    )

    transcript_data = await db.get_transcript(request.meeting_id)
    transcript = transcript_data["content"] if transcript_data else None
    transcript_words: list[Word] = []
    if transcript_data and transcript_data.get("words_json"):
        try:
            raw_words = json.loads(transcript_data["words_json"])
            transcript_words = [Word(**w) for w in raw_words]
        except Exception:
            logger.exception("failed to decode words_json")

    summaries = [
        {
            "template_id": s["template_id"],
            "content": s["content"],
            "model_used": s.get("model_id") or "",
            "backend": s.get("backend") or "",
            "generated_at": s.get("created_at") or "",
        }
        for s in summaries_for_flag
    ]

    recording = await db.get_recording(request.meeting_id)
    audio_path = recording["audio_path"] if recording else None

    speaker_rows = await db.list_speakers(request.meeting_id)
    speakers = [SpeakerInfo(id=s["speaker_id"], label=s.get("label")) for s in speaker_rows]

    await send(
        MeetingDetail(
            job_id=request.job_id,
            meeting=meeting,
            transcript=transcript,
            transcript_words=transcript_words,
            summaries=summaries,
            audio_path=audio_path,
            speakers=speakers,
        )
    )


async def handle_search(
    db: Database,
    audit: AuditLogger,
    request: SearchRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    results = await db.search(request.query, request.limit)
    hits = [
        SearchHit(
            meeting_id=r["meeting_id"],
            type=r["type"],
            snippet=r["snippet"],
            rank=r["rank"],
        )
        for r in results
    ]
    await send(SearchResults(job_id=request.job_id, query=request.query, hits=hits))


async def handle_export(
    db: Database,
    audit: AuditLogger,
    request: ExportRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    from stenopad.config import paths
    from stenopad.export import ExportError
    from stenopad.export import ExportRequest as ExportReq
    from stenopad.export import export

    try:
        # Fetch meeting data
        meeting = await db.get_meeting(request.meeting_id)
        if not meeting:
            await _send_error(
                send,
                request.job_id,
                "MEETING_NOT_FOUND",
                f"Meeting not found: {request.meeting_id}",
            )
            return

        # Fetch summaries (use the first one, or empty if none)
        summaries = await db.list_summaries(request.meeting_id)
        summary_markdown = summaries[0]["content"] if summaries else ""

        # Fetch transcript
        transcript_data = await db.get_transcript(request.meeting_id)
        transcript_markdown = transcript_data["content"] if transcript_data else None

        # Build metadata
        metadata = {
            "meeting_id": request.meeting_id,
            "title": meeting.get("title", "Untitled Meeting"),
            "created_at": meeting.get("created_at", ""),
        }
        if summaries:
            metadata["model"] = summaries[0].get("model_id", "")
            metadata["backend"] = summaries[0].get("backend", "")

        # Map frontend format strings to backend formats
        format_map: dict[str, str] = {"txt": "text", "json": "markdown"}
        mapped_format = format_map.get(request.format, request.format)
        # Ensure the mapped format is a valid ExportFormat literal
        if mapped_format not in ("markdown", "pdf", "docx", "text", "confluence"):
            mapped_format = "markdown"

        # Build export request
        export_req = ExportReq(
            meeting_id=request.meeting_id,
            format=mapped_format,  # type: ignore[arg-type]
            summary_markdown=summary_markdown,
            transcript_markdown=transcript_markdown,
            metadata=metadata,
        )

        # Resolve output directory
        out_dir = get_settings().export_dir or paths.app_support_dir() / "exports"

        # Export
        result = await export(export_req, out_dir)

        await send(ExportComplete(job_id=request.job_id, path=str(result.path)))
        await audit.log(
            "export",
            request.meeting_id,
            {"format": request.format, "path": str(result.path), "bytes": result.bytes_written},
        )
    except ExportError as e:
        await _send_error(send, request.job_id, "EXPORT_FAILED", str(e))
    except Exception as e:  # noqa: BLE001
        logger.exception("export failed")
        await _send_error(send, request.job_id, "EXPORT_FAILED", str(e))


async def handle_update_transcript_word(
    db: Database,
    audit: AuditLogger,
    request: UpdateTranscriptWordRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    try:
        transcript = await db.get_transcript(request.meeting_id)
        if not transcript:
            await _send_error(
                send,
                request.job_id,
                "TRANSCRIPT_NOT_FOUND",
                f"No transcript for meeting: {request.meeting_id}",
            )
            return

        words = json.loads(transcript.get("words_json") or "[]")
        if not 0 <= request.word_index < len(words):
            await _send_error(
                send,
                request.job_id,
                "WORD_INDEX_OUT_OF_RANGE",
                f"word_index {request.word_index} out of range (0..{len(words) - 1})",
            )
            return

        words[request.word_index]["text"] = request.new_text
        # Keep `content` in sync with the edited words — the rest of the codebase
        # derives content as " ".join(w.text) (see handle_align), and the FTS
        # search index / export read from content.
        content_text = " ".join(w.get("text", "") for w in words)
        await db.update_transcript(
            request.meeting_id,
            content=content_text,
            words_json=json.dumps(words),
        )

        await send(
            UpdateTranscriptWordComplete(
                job_id=request.job_id,
                meeting_id=request.meeting_id,
                word_index=request.word_index,
                new_text=request.new_text,
            )
        )
        await audit.log(
            "update_transcript_word",
            request.meeting_id,
            {"word_index": request.word_index},
        )
    except Exception as e:  # noqa: BLE001
        logger.exception("update_transcript_word failed")
        await _send_error(send, request.job_id, "UPDATE_TRANSCRIPT_WORD_FAILED", str(e))


async def handle_update_speaker_label(
    db: Database,
    audit: AuditLogger,
    request: UpdateSpeakerLabelRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    try:
        # upsert_speaker is idempotent: INSERT OR REPLACE on (speaker_id, meeting_id).
        await db.upsert_speaker(request.speaker_id, request.meeting_id, request.label)

        await send(
            UpdateSpeakerLabelComplete(
                job_id=request.job_id,
                meeting_id=request.meeting_id,
                speaker_id=request.speaker_id,
                label=request.label,
            )
        )
        await audit.log(
            "update_speaker_label",
            request.meeting_id,
            {"speaker_id": request.speaker_id},
        )
    except Exception as e:  # noqa: BLE001
        logger.exception("update_speaker_label failed")
        await _send_error(send, request.job_id, "UPDATE_SPEAKER_LABEL_FAILED", str(e))


# Best-effort suppress noisy unused-import warnings if ruff misses the dynamic dispatcher.
_ = asyncio  # kept import in case future handlers spawn tasks


async def handle_audit_query(
    db: Database,
    audit: AuditLogger,
    request: AuditQueryRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    try:
        entries_raw, total = await audit.query(
            limit=request.limit,
            offset=request.offset,
            event_types=request.event_types,
            meeting_id=request.meeting_id,
            since_iso=request.since,
        )
        entries = [AuditEntry(**e) for e in entries_raw]
        await send(AuditList(job_id=request.job_id, entries=entries, total=total))
    except Exception as e:  # noqa: BLE001
        logger.exception("audit_query failed")
        await _send_error(send, request.job_id, "AUDIT_QUERY_FAILED", str(e))


async def handle_ollama_list_models(
    db: Database,
    audit: AuditLogger,
    request: OllamaListModelsRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    from stenopad.summarize import ollama_admin

    try:
        models = await ollama_admin.list_models(get_settings().ollama_host)
        await send(OllamaListModelsResponse(job_id=request.job_id, models=models))
    except Exception as e:  # noqa: BLE001
        logger.exception("ollama_list_models failed")
        await _send_error(send, request.job_id, "OLLAMA_LIST_FAILED", str(e))


async def handle_ollama_pull(
    db: Database,
    audit: AuditLogger,
    request: OllamaPullRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    from stenopad.summarize import ollama_admin

    try:
        async for progress in ollama_admin.pull_model(request.model, get_settings().ollama_host):
            await send(
                OllamaPullProgress(
                    job_id=request.job_id,
                    request_id=request.request_id,
                    status=progress.get("status", ""),
                    completed=progress.get("completed"),
                    total=progress.get("total"),
                )
            )
        await send(
            OllamaPullComplete(
                job_id=request.job_id, request_id=request.request_id, model=request.model
            )
        )
        await audit.log("ollama_pull", None, {"model": request.model})
    except Exception as e:  # noqa: BLE001
        logger.exception("ollama_pull failed")
        await _send_error(send, request.job_id, "OLLAMA_PULL_FAILED", str(e))


# Streaming transcription state manager
_streaming_sessions: dict[str, dict[str, Any]] = {}


async def handle_transcribe_stream_start(
    db: Database,
    audit: AuditLogger,
    request: TranscribeStreamStart,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    """Start a streaming transcription session."""
    try:
        # Create transcriber instance
        transcriber = ParakeetTranscriber(model_id=get_settings().parakeet_model)

        # Create queue for audio chunks
        queue: asyncio.Queue[bytes | None] = asyncio.Queue()

        async def chunk_iterator() -> AsyncIterator[bytes]:
            """Async iterator that yields chunks from the queue."""
            while True:
                chunk = await queue.get()
                if chunk is None:  # Sentinel value
                    break
                yield chunk

        async def on_partial(words_dicts: list[dict[str, Any]]) -> None:
            """Send partial results."""
            await send(
                TranscribeStreamPartial(
                    job_id=request.job_id,
                    request_id=request.request_id,
                    words=words_dicts,
                )
            )

        # Start background task
        task = asyncio.create_task(transcriber.transcribe_stream(chunk_iterator(), on_partial))

        # Store session state
        _streaming_sessions[request.request_id] = {
            "queue": queue,
            "task": task,
            "transcriber": transcriber,
        }

    except ParakeetModelMissingError as e:
        await _send_error(send, request.job_id, "MODEL_NOT_FOUND", str(e))
    except Exception as e:  # noqa: BLE001
        logger.exception("transcribe_stream_start failed")
        await _send_error(send, request.job_id, "STREAM_START_FAILED", str(e))


async def handle_transcribe_stream_chunk(
    db: Database,
    audit: AuditLogger,
    request: TranscribeStreamChunk,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    """Handle incoming audio chunk for streaming transcription."""
    import base64

    session = _streaming_sessions.get(request.request_id)
    if not session:
        await _send_error(
            send,
            request.job_id,
            "SESSION_NOT_FOUND",
            f"No streaming session found for request_id: {request.request_id}",
        )
        return

    try:
        # Decode base64 PCM data
        pcm_bytes = base64.b64decode(request.pcm_b64)

        # Put chunk in queue
        await session["queue"].put(pcm_bytes)

    except Exception as e:  # noqa: BLE001
        logger.exception("transcribe_stream_chunk failed")
        await _send_error(send, request.job_id, "STREAM_CHUNK_FAILED", str(e))


async def handle_transcribe_stream_stop(
    db: Database,
    audit: AuditLogger,
    request: TranscribeStreamStop,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    """Stop streaming transcription session and return final result."""
    session = _streaming_sessions.pop(request.request_id, None)
    if not session:
        await _send_error(
            send,
            request.job_id,
            "SESSION_NOT_FOUND",
            f"No streaming session found for request_id: {request.request_id}",
        )
        return

    try:
        # Signal end of stream
        await session["queue"].put(None)

        # Wait for transcription to complete
        result = await session["task"]

        # Send final result
        words_dicts = [{"text": w.text, "start": w.start, "end": w.end} for w in result["words"]]
        await send(
            TranscribeStreamComplete(
                job_id=request.job_id,
                request_id=request.request_id,
                words=words_dicts,
            )
        )

    except Exception as e:  # noqa: BLE001
        logger.exception("transcribe_stream_stop failed")
        await _send_error(send, request.job_id, "STREAM_STOP_FAILED", str(e))


# Module-level Parakeet singleton — avoids reloading the model on every
# transcribe_window call (the polling loop fires every few seconds).
_parakeet_singleton: ParakeetTranscriber | None = None


def _get_parakeet() -> ParakeetTranscriber:
    global _parakeet_singleton
    if _parakeet_singleton is None:
        _parakeet_singleton = ParakeetTranscriber(model_id=get_settings().parakeet_model)
    return _parakeet_singleton


async def handle_transcribe_window(
    db: Database,
    audit: AuditLogger,
    request: TranscribeWindowRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    """Transcribe the last `window_s` seconds of a (possibly growing) WAV file.

    Single-shot, no DB persist. Used by the live-transcript polling loop.
    """
    try:
        path = Path(request.file_path)
        if not path.exists():
            await _send_error(
                send,
                request.job_id,
                "FILE_NOT_FOUND",
                f"audio file not found: {request.file_path}",
            )
            return

        # Standard WAV header is 44 bytes; Swift uses 16 kHz / stereo / 16-bit.
        header_size = 44
        bytes_per_sec = 2 * 2 * 16000
        window_bytes = int(request.window_s * bytes_per_sec)

        file_size = path.stat().st_size
        if file_size <= header_size:
            await send(
                TranscribeWindowResult(
                    job_id=request.job_id,
                    request_id=request.request_id,
                    words=[],
                )
            )
            return

        data_bytes = file_size - header_size
        read_bytes = min(window_bytes, data_bytes)
        offset = file_size - read_bytes
        # Offset of this slice's start in seconds from recording start.
        # Used to convert word times (relative to slice) into absolute times.
        window_start_s = (offset - header_size) / bytes_per_sec

        def _read_slice() -> bytes:
            with open(path, "rb") as f:
                f.seek(offset)
                return f.read(read_bytes)

        pcm_bytes = await asyncio.to_thread(_read_slice)

        # Mix stereo 16-bit PCM to mono using pure-Python struct so we don't
        # need numpy in dev environments without the `ml` extras installed.
        import struct
        import tempfile

        stereo_count = len(pcm_bytes) // 2
        # Drop a trailing odd sample if the slice doesn't align to a stereo frame.
        if stereo_count % 2 != 0:
            stereo_count -= 1
        samples = struct.unpack(f"<{stereo_count}h", pcm_bytes[: stereo_count * 2])
        mono_bytes = bytearray(stereo_count)  # 2 bytes per mono sample
        mono_bytes = bytearray()
        for i in range(0, stereo_count, 2):
            mixed = (samples[i] + samples[i + 1]) // 2
            mono_bytes += struct.pack("<h", mixed)

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = Path(tmp.name)

        try:
            await asyncio.to_thread(_write_mono_wav_bytes, tmp_path, bytes(mono_bytes))

            if request.stt_backend == "parakeet":
                # Cold-load can take 10-30 s on Apple Silicon (MLX graph compile
                # + weight load). Surface a Progress event keyed on request_id
                # so the live-transcript overlay can show "Loading model..."
                # instead of staying empty. We route via request_id (not job_id)
                # because the polling loop sends no job_id — pipeline.ts filters
                # ml:progress by job_id so this won't collide with the post-stop
                # transcription progress bar (§5.5+§5.6 UAT 2026-05-20).
                if _parakeet_singleton is None:
                    await send(
                        Progress(
                            job_id=request.request_id,
                            percent=0.0,
                            message="Loading Parakeet model...",
                        )
                    )
                transcriber = _get_parakeet()
                result = await transcriber.transcribe_file(tmp_path, language=request.language)
                words = result.get("words", [])
                # Shift word times to absolute (relative to recording start, not slice).
                words_dicts = [
                    {
                        "text": w.text,
                        "start": w.start + window_start_s,
                        "end": w.end + window_start_s,
                    }
                    for w in words
                ]
            else:
                # Whisper path — reuse the existing transcriber, no DB write.
                wt = WhisperTranscriber(model_id=get_settings().stt_model, vocab=[])
                result = await wt.transcribe(tmp_path, language=request.language, vocab_boost=[])
                # Shift word times to absolute (relative to recording start, not slice).
                words_dicts = [
                    {
                        "text": w.text,
                        "start": w.start + window_start_s,
                        "end": w.end + window_start_s,
                    }
                    for w in result.get("words", [])
                ]
        finally:
            tmp_path.unlink(missing_ok=True)

        await send(
            TranscribeWindowResult(
                job_id=request.job_id,
                request_id=request.request_id,
                words=words_dicts,
                window_start_s=window_start_s,
            )
        )

    except Exception as e:  # noqa: BLE001
        logger.exception("transcribe_window failed")
        await _send_error(send, request.job_id, "TRANSCRIBE_WINDOW_FAILED", str(e))


def _write_mono_wav_bytes(path: Path, mono_pcm: bytes) -> None:
    """Write a mono 16 kHz 16-bit PCM wav file from raw bytes (sync helper for to_thread)."""
    import wave

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(mono_pcm)


def _wav_duration_or_none(path: Path) -> float | None:
    """Seconds of audio in a WAV, or None if it cannot be read.

    A meeting is still worth creating when its audio is unreadable, so every
    failure here is silent: a missing duration is a cosmetic gap in the library
    list, not a reason to lose the recording.
    """
    try:
        with wave.open(str(path), "rb") as handle:
            frames = handle.getnframes()
            rate = handle.getframerate()
    except Exception:
        return None
    return frames / rate if rate else None


async def handle_create_meeting(
    db: Database,
    audit: AuditLogger,
    request: CreateMeetingRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    """Insert a meeting row before the recording pipeline writes transcripts/summaries.

    Called by `pipeline.ts` immediately after the user stops a recording. Without
    this row the Library view cannot find the meeting and summarize/export fail
    with MEETING_NOT_FOUND. Idempotent: re-creating the same meeting_id raises
    sqlite IntegrityError → we surface MEETING_EXISTS so the caller can recover.
    """
    try:
        await db.create_meeting(request.meeting_id, request.title, metadata=request.metadata)
        # If the recording pipeline gave us an audio_path, register a recording
        # row right away so audio playback and downstream transcribe work later.
        if request.audio_path:
            try:
                await db.create_recording(
                    recording_id=str(uuid.uuid4()),
                    meeting_id=request.meeting_id,
                    audio_path=request.audio_path,
                    duration_seconds=(
                        request.duration_seconds
                        if request.duration_seconds is not None
                        # The helper reports durationSec on stop and the protocol
                        # carries it, but no client has ever sent it — 44 of 53
                        # meetings in a real library had a NULL duration. Reading
                        # the WAV header covers every client and every capture
                        # path, and costs one open().
                        else _wav_duration_or_none(Path(request.audio_path))
                    ),
                )
            except Exception:
                logger.exception("recording row insert failed (non-fatal)")
        await send(MeetingCreated(job_id=request.job_id, meeting_id=request.meeting_id))
        await audit.log(
            "create_meeting",
            request.meeting_id,
            {
                "title": request.title,
                "metadata": request.metadata or {},
                "audio_path": request.audio_path,
            },
        )
    except Exception as e:  # noqa: BLE001
        # UNIQUE constraint on meeting_id is the only expected failure; surface it
        # distinctly so the frontend can choose retry-vs-overwrite.
        code = "MEETING_EXISTS" if "UNIQUE" in str(e).upper() else "CREATE_MEETING_FAILED"
        logger.exception("create_meeting failed")
        await _send_error(send, request.job_id, code, str(e))


async def handle_delete_meeting(
    db: Database,
    audit: AuditLogger,
    request: DeleteMeetingRequest,
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    """Delete a meeting and all related records (cascade).

    Removes the meeting row and all child records (recordings, transcripts,
    summaries, speakers). Audit log entries are preserved via ON DELETE SET NULL.
    """
    try:
        # Check existence first: audit FK to meetings is enforced on INSERT, so
        # auditing a non-existent meeting_id fails with "FOREIGN KEY constraint".
        # Only audit when the meeting exists.
        meeting = await db.get_meeting(request.meeting_id)
        if not meeting:
            await _send_error(send, request.job_id, "MEETING_NOT_FOUND", request.meeting_id)
            return
        # Audit BEFORE delete: FK to meetings is enforced on INSERT, so logging
        # after the cascade delete would fail. The ON DELETE SET NULL on
        # audit_log.meeting_id will null this row's meeting_id reference when
        # the cascade runs, preserving compliance trail.
        await audit.log("delete_meeting", request.meeting_id, {})
        rowcount = await db.delete_meeting(request.meeting_id)
        # rowcount should always be 1 here since we just checked existence, but
        # handle the race condition gracefully.
        if rowcount == 0:
            await _send_error(send, request.job_id, "MEETING_NOT_FOUND", request.meeting_id)
            return
        await send(MeetingDeleted(job_id=request.job_id, meeting_id=request.meeting_id))
    except Exception as e:  # noqa: BLE001
        logger.exception("delete_meeting failed")
        await _send_error(send, request.job_id, "DELETE_MEETING_FAILED", str(e))


async def handle_update_settings(
    db: Database,
    audit: AuditLogger,
    request: "UpdateSettingsRequest",
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    """Update live sidecar settings singleton.

    Mutates _SETTINGS in place so subsequent handler calls see the new values.
    Wave 2 will refactor handlers to call get_settings() at request-time instead
    of reading the module-level _SETTINGS directly.
    """
    try:
        from stenopad.config.settings import get_settings, persisted_settings_path
        from stenopad.models.messages import SettingsUpdated

        applied = get_settings().apply_updates(request.updates)
        # Best-effort persist. The singleton is already mutated, so a save
        # failure must not fail the IPC response — it would lie to JS.
        try:
            get_settings().save_to_disk(persisted_settings_path())
        except Exception:
            logger.exception("settings persist after apply_updates failed (non-fatal)")
        await send(SettingsUpdated(job_id=request.job_id, applied=applied))
        await audit.log("update_settings", None, {"applied": applied, "updates": request.updates})
    except ValueError as e:
        await _send_error(send, request.job_id, "BAD_FIELD", str(e))
    except Exception as e:  # noqa: BLE001
        logger.exception("update_settings failed")
        await _send_error(send, request.job_id, "UPDATE_SETTINGS_FAILED", str(e))


async def handle_model_installed(
    db: Database,
    audit: AuditLogger,
    request: "ModelInstalledRequest",
    send: Callable[[OutgoingMessage], Any],
    jobs: JobManager,
) -> None:
    """Check if a model is installed on disk (HuggingFace cache or Ollama daemon).

    Returns disk-truth: does the model actually exist? For HF models we check the
    cache directory; for Ollama we query the daemon's /api/tags endpoint.
    """
    from stenopad.config.settings import get_settings
    from stenopad.models.messages import ModelInstalledResult

    s = get_settings()
    kind = request.kind

    # Resolve model_id from kind if not provided
    if request.model_id:
        model_id = request.model_id
    elif kind == "stt_whisper":
        model_id = s.stt_model  # whisper is the canonical "stt_model" field
    elif kind == "stt_parakeet":
        model_id = s.parakeet_model
    elif kind == "diarization":
        model_id = s.diarization_model
    elif kind == "ner":
        model_id = s.ner_gliner_model
    elif kind == "llm":
        model_id = s.llm_gguf_repo
    elif kind == "llm_mlx_lm":
        # mlx_lm summaries pull from the HF hub (mlx-community/...), so they
        # land in the same HF cache as the STT/NER models — the HF branch below
        # checks them. Default to the configured small model when unspecified.
        model_id = s.default_small_model
    elif kind == "ollama":
        await _send_error(send, request.job_id, "BAD_FIELD", "ollama requires explicit model_id")
        return
    else:
        await _send_error(send, request.job_id, "BAD_FIELD", f"unknown kind: {kind}")
        return

    # Compute disk truth
    if kind == "ollama":
        from stenopad.summarize.ollama_admin import list_models

        models = await list_models(s.ollama_host)  # returns list of {name, size, ...}
        match = next((m for m in models if m.get("name") == model_id), None)
        await send(
            ModelInstalledResult(
                job_id=request.job_id,
                kind=kind,
                model_id=model_id,
                installed=match is not None,
                path=None,  # Ollama hides paths behind its daemon
                size_bytes=match.get("size") if match else None,
            )
        )
        return

    # HF kinds
    from pathlib import Path

    import os

    if kind == "llm":
        from stenopad.llm import resolve_gguf
        from stenopad.llm.server import LlamaServerError

        try:
            gguf = resolve_gguf(model_id, s.llm_gguf_file)
        except LlamaServerError:
            gguf = None
        await send(
            ModelInstalledResult(
                job_id=request.job_id,
                kind=kind,
                model_id=model_id,
                installed=gguf is not None,
                path=str(gguf) if gguf else None,
                size_bytes=gguf.stat().st_size if gguf else None,
            )
        )
        return

    if kind == "diarization":
        # Honour PYANNOTE_CACHE chain
        cache_root = Path(os.environ.get("PYANNOTE_CACHE") or Path.home() / ".cache/torch/pyannote")
    else:
        # HF cache: HF_HUB_CACHE env var, else HF_HOME/hub, else ~/.cache/huggingface/hub
        cache_root = Path(
            os.environ.get("HF_HUB_CACHE")
            or (
                Path(os.environ["HF_HOME"]) / "hub"
                if "HF_HOME" in os.environ
                else Path.home() / ".cache" / "huggingface" / "hub"
            )
        )
    cache_dir = cache_root / f"models--{model_id.replace('/', '--')}"

    installed = cache_dir.exists() and any(cache_dir.iterdir())
    size_bytes = (
        sum(p.stat().st_size for p in cache_dir.rglob("*") if p.is_file()) if installed else None
    )

    await send(
        ModelInstalledResult(
            job_id=request.job_id,
            kind=kind,
            model_id=model_id,
            installed=installed,
            path=str(cache_dir) if installed else None,
            size_bytes=size_bytes,
        )
    )
