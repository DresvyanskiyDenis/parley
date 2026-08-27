from __future__ import annotations

from typing import Any, Callable

from stenopad.audit.logger import AuditLogger
from stenopad.models.messages import (
    AlignRequest,
    AnonymizeRequest,
    AuditQueryRequest,
    CancelRequest,
    CreateMeetingRequest,
    DeleteMeetingRequest,
    DeleteTemplateRequest,
    DiarizeRequest,
    ErrorEvent,
    ExportRequest,
    GetMeetingRequest,
    GetTemplateRequest,
    IncomingMessage,
    ListMeetingsRequest,
    ListModelsRequest,
    ListTemplatesRequest,
    ModelInstalledRequest,
    OllamaListModelsRequest,
    OllamaPullRequest,
    OutgoingMessage,
    Ping,
    PrefetchModelRequest,
    ProbeModelsRequest,
    ResetTemplatesRequest,
    SaveTemplateRequest,
    SearchRequest,
    SummarizeRequest,
    TranscribeRequest,
    TranscribeStreamChunk,
    TranscribeStreamStart,
    TranscribeStreamStop,
    TranscribeWindowRequest,
    UpdateSettingsRequest,
    UpdateSpeakerLabelRequest,
    UpdateTranscriptWordRequest,
)
from stenopad.sidecar import handlers
from stenopad.sidecar._prefetch import handle_prefetch_model
from stenopad.sidecar._probe import handle_probe_models
from stenopad.sidecar.jobs import JobManager
from stenopad.storage.db import Database


class Dispatcher:
    """Dispatcher that routes incoming messages to handlers."""

    def __init__(self, db: Database, audit: AuditLogger, jobs: JobManager) -> None:
        self.db = db
        self.audit = audit
        self.jobs = jobs

    async def dispatch(
        self, request: IncomingMessage, send: Callable[[OutgoingMessage], Any]
    ) -> None:
        """Dispatch a request to the appropriate handler with error handling."""
        try:
            if isinstance(request, ProbeModelsRequest):
                await handle_probe_models(request, send)
            elif isinstance(request, Ping):
                await handlers.handle_ping(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, TranscribeRequest):
                await handlers.handle_transcribe(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, DiarizeRequest):
                await handlers.handle_diarize(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, AlignRequest):
                await handlers.handle_align(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, SummarizeRequest):
                await handlers.handle_summarize(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, AnonymizeRequest):
                await handlers.handle_anonymize(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, ListTemplatesRequest):
                await handlers.handle_list_templates(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, GetTemplateRequest):
                await handlers.handle_get_template(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, SaveTemplateRequest):
                await handlers.handle_save_template(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, DeleteTemplateRequest):
                await handlers.handle_delete_template(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, ResetTemplatesRequest):
                await handlers.handle_reset_templates(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, ListModelsRequest):
                await handlers.handle_list_models(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, CancelRequest):
                await handlers.handle_cancel(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, ListMeetingsRequest):
                await handlers.handle_list_meetings(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, GetMeetingRequest):
                await handlers.handle_get_meeting(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, CreateMeetingRequest):
                await handlers.handle_create_meeting(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, DeleteMeetingRequest):
                await handlers.handle_delete_meeting(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, UpdateSettingsRequest):
                await handlers.handle_update_settings(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, SearchRequest):
                await handlers.handle_search(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, ExportRequest):
                await handlers.handle_export(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, UpdateTranscriptWordRequest):
                await handlers.handle_update_transcript_word(
                    self.db, self.audit, request, send, self.jobs
                )
            elif isinstance(request, UpdateSpeakerLabelRequest):
                await handlers.handle_update_speaker_label(
                    self.db, self.audit, request, send, self.jobs
                )
            elif isinstance(request, AuditQueryRequest):
                await handlers.handle_audit_query(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, OllamaListModelsRequest):
                await handlers.handle_ollama_list_models(
                    self.db, self.audit, request, send, self.jobs
                )
            elif isinstance(request, OllamaPullRequest):
                await handlers.handle_ollama_pull(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, TranscribeStreamStart):
                await handlers.handle_transcribe_stream_start(
                    self.db, self.audit, request, send, self.jobs
                )
            elif isinstance(request, TranscribeStreamChunk):
                await handlers.handle_transcribe_stream_chunk(
                    self.db, self.audit, request, send, self.jobs
                )
            elif isinstance(request, TranscribeStreamStop):
                await handlers.handle_transcribe_stream_stop(
                    self.db, self.audit, request, send, self.jobs
                )
            elif isinstance(request, TranscribeWindowRequest):
                await handlers.handle_transcribe_window(
                    self.db, self.audit, request, send, self.jobs
                )
            elif isinstance(request, PrefetchModelRequest):
                await handle_prefetch_model(self.db, self.audit, request, send, self.jobs)
            elif isinstance(request, ModelInstalledRequest):
                await handlers.handle_model_installed(self.db, self.audit, request, send, self.jobs)
            else:
                raise ValueError(f"Unknown request type: {request.type}")

        except Exception as e:
            job_id = getattr(request, "job_id", None)
            await send(
                ErrorEvent(
                    job_id=job_id,
                    error_code="DISPATCH_ERROR",
                    message=str(e),
                    details={"exception": type(e).__name__},
                )
            )
