from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, Field


class Word(BaseModel):
    """A single transcribed word with timing."""

    text: str
    start: float
    end: float
    speaker: str | None = None


class DiarSegment(BaseModel):
    """A diarization segment."""

    start: float
    end: float
    speaker_id: str


class Template(BaseModel):
    """A prompt template for summarization."""

    id: str
    name: str
    description: str = ""
    system_prompt: str
    language: str = "en"
    model_id: str | None = None
    backend: str | None = None
    is_builtin: bool = False


# Request messages
class Ping(BaseModel):
    """Ping request."""

    type: Literal["ping"] = "ping"
    job_id: str | None = None


class TranscribeRequest(BaseModel):
    """Request to transcribe audio."""

    type: Literal["transcribe"] = "transcribe"
    job_id: str | None = None
    audio_path: str
    meeting_id: str
    language: str | None = None
    vocab_boost: list[str] = []
    stt_backend: Literal["whisper", "parakeet"] = "whisper"
    # When true, skip persisting the raw transcript. The caller is expected to
    # follow up with an anonymize request that will persist the redacted version.
    anonymise: bool = False


class DiarizeRequest(BaseModel):
    """Request to diarize audio."""

    type: Literal["diarize"] = "diarize"
    job_id: str | None = None
    audio_path: str
    meeting_id: str


class AlignRequest(BaseModel):
    """Request to align words with diarization segments."""

    type: Literal["align"] = "align"
    job_id: str | None = None
    words: list[Word]
    segments: list[DiarSegment]
    # When set, the aligned words are persisted to this meeting's transcript
    # (overwriting any prior raw transcript) and each unique speaker_id from
    # the segments is upserted into the speakers table. Anonymise-following
    # pipelines should leave this None and let handle_anonymize persist instead.
    meeting_id: str | None = None


class SummarizeRequest(BaseModel):
    """Request to summarize a transcript."""

    type: Literal["summarize"] = "summarize"
    job_id: str | None = None
    meeting_id: str
    template_id: str
    text: str
    language: str | None = "en"
    # Per-call override. Takes precedence over template.model_id and the
    # global default_small_model setting. Lets the Meeting view's inline
    # picker pick a different model than what the template pins.
    model_id: str | None = None


class AnonymizeRequest(BaseModel):
    """Request to anonymize PII in text."""

    type: Literal["anonymize"] = "anonymize"
    job_id: str | None = None
    text: str = ""
    words: list[Word] = Field(default_factory=list)
    speakers: list[dict[str, str | None]] | None = None
    # When set, the redacted result is persisted to this meeting's transcript
    # (overwriting any prior raw transcript) and is_anonymised is set true.
    meeting_id: str | None = None
    language: str | None = None
    model_id: str | None = None


class ListTemplatesRequest(BaseModel):
    """Request to list all templates."""

    type: Literal["list_templates"] = "list_templates"
    job_id: str | None = None


class GetTemplateRequest(BaseModel):
    """Request to get a specific template."""

    type: Literal["get_template"] = "get_template"
    job_id: str | None = None
    template_id: str


class SaveTemplateRequest(BaseModel):
    """Request to save a template."""

    type: Literal["save_template"] = "save_template"
    job_id: str | None = None
    template: Template


class DeleteTemplateRequest(BaseModel):
    """Request to delete a template."""

    type: Literal["delete_template"] = "delete_template"
    job_id: str | None = None
    template_id: str


class ResetTemplatesRequest(BaseModel):
    """Request to reset templates to built-in defaults."""

    type: Literal["reset_templates"] = "reset_templates"
    job_id: str | None = None


class ListModelsRequest(BaseModel):
    """Request to list available models."""

    type: Literal["list_models"] = "list_models"
    job_id: str | None = None


class CancelRequest(BaseModel):
    """Request to cancel a job."""

    type: Literal["cancel"] = "cancel"
    job_id: str


class ListMeetingsRequest(BaseModel):
    """Request to list meetings."""

    type: Literal["list_meetings"] = "list_meetings"
    job_id: str | None = None
    limit: int = 50
    offset: int = 0


class GetMeetingRequest(BaseModel):
    """Request to get a specific meeting."""

    type: Literal["get_meeting"] = "get_meeting"
    job_id: str | None = None
    meeting_id: str


class CreateMeetingRequest(BaseModel):
    """Request to create a new meeting record (called by the recording pipeline
    just before transcribe — without this row, summarize/export and the
    Library view cannot find the meeting later).
    """

    type: Literal["create_meeting"] = "create_meeting"
    job_id: str | None = None
    meeting_id: str
    title: str
    metadata: dict[str, Any] | None = None
    audio_path: str | None = None
    duration_seconds: float | None = None


class DeleteMeetingRequest(BaseModel):
    """Request to delete a meeting and all its related data (cascade)."""

    type: Literal["delete_meeting"] = "delete_meeting"
    job_id: str | None = None
    meeting_id: str


class UpdateSettingsRequest(BaseModel):
    """Request to update live sidecar settings."""

    type: Literal["update_settings"] = "update_settings"
    job_id: str | None = None
    updates: dict[str, Any]


class SearchRequest(BaseModel):
    """Request to search transcripts and summaries."""

    type: Literal["search"] = "search"
    job_id: str | None = None
    query: str
    limit: int = 20


class ExportRequest(BaseModel):
    """Request to export meeting data."""

    type: Literal["export"] = "export"
    job_id: str | None = None
    meeting_id: str
    format: Literal["markdown", "pdf", "docx", "text", "confluence", "txt", "json"] = "markdown"


class UpdateTranscriptWordRequest(BaseModel):
    """Request to persist a single transcript word edit.

    The UI lets a user double-click a word in the transcript and retype it.
    Without this request the edit lives only in the Zustand store and is lost
    when the store rehydrates from the sidecar DB on reload/restart.
    """

    type: Literal["update_transcript_word"] = "update_transcript_word"
    job_id: str | None = None
    meeting_id: str
    word_index: int
    new_text: str


class UpdateSpeakerLabelRequest(BaseModel):
    """Request to persist a speaker label rename.

    The UI lets a user rename a diarized speaker (e.g. "Speaker 1" -> "Alice").
    Without this request the rename lives only in the Zustand store and is lost
    when the store rehydrates from the sidecar DB on reload/restart.
    """

    type: Literal["update_speaker_label"] = "update_speaker_label"
    job_id: str | None = None
    meeting_id: str
    speaker_id: str
    label: str | None = None


class AuditQueryRequest(BaseModel):
    """Request to query audit log."""

    type: Literal["audit_query"] = "audit_query"
    job_id: str | None = None
    limit: int = 100
    offset: int = 0
    event_types: list[str] | None = None
    meeting_id: str | None = None
    since: str | None = None


class OllamaListModelsRequest(BaseModel):
    """Request to list Ollama models."""

    type: Literal["ollama_list_models"] = "ollama_list_models"
    job_id: str | None = None


class OllamaPullRequest(BaseModel):
    """Request to pull an Ollama model."""

    type: Literal["ollama_pull"] = "ollama_pull"
    job_id: str | None = None
    request_id: str
    model: str


class TranscribeStreamStart(BaseModel):
    """Start streaming transcription."""

    type: Literal["transcribe_stream_start"] = "transcribe_stream_start"
    job_id: str | None = None
    request_id: str
    sample_rate: int = 16000
    language: str = "en"


class TranscribeStreamChunk(BaseModel):
    """Stream audio chunk for transcription."""

    type: Literal["transcribe_stream_chunk"] = "transcribe_stream_chunk"
    job_id: str | None = None
    request_id: str
    pcm_b64: str


class TranscribeStreamStop(BaseModel):
    """Stop streaming transcription."""

    type: Literal["transcribe_stream_stop"] = "transcribe_stream_stop"
    job_id: str | None = None
    request_id: str


# Response messages
class Pong(BaseModel):
    """Pong response."""

    type: Literal["pong"] = "pong"
    job_id: str | None = None


class TranscribeComplete(BaseModel):
    """Transcription complete response."""

    type: Literal["transcribe_complete"] = "transcribe_complete"
    job_id: str | None = None
    words: list[Word]


class DiarizeComplete(BaseModel):
    """Diarization complete response."""

    type: Literal["diarize_complete"] = "diarize_complete"
    job_id: str | None = None
    segments: list[DiarSegment]


class AlignComplete(BaseModel):
    """Alignment complete response."""

    type: Literal["align_complete"] = "align_complete"
    job_id: str | None = None
    words: list[Word]


class SummarizeComplete(BaseModel):
    """Summarization complete response."""

    type: Literal["summarize_complete"] = "summarize_complete"
    job_id: str | None = None
    summary: str
    prompt_used: str = ""
    model_used: str = ""
    backend: str = ""
    generated_at: str = ""


class AnonymizeComplete(BaseModel):
    """Anonymization complete response."""

    type: Literal["anonymize_complete"] = "anonymize_complete"
    job_id: str | None = None
    text: str
    mapping: dict[str, str]


class TemplatesList(BaseModel):
    """List of templates response."""

    type: Literal["templates_list"] = "templates_list"
    job_id: str | None = None
    templates: list[Template]


class TemplateDetail(BaseModel):
    """Template detail response."""

    type: Literal["template_detail"] = "template_detail"
    job_id: str | None = None
    template: Template


class TemplatesSaved(BaseModel):
    """Template saved response."""

    type: Literal["template_saved"] = "template_saved"
    job_id: str | None = None
    template_id: str


class TemplateDeleted(BaseModel):
    """Template deleted response."""

    type: Literal["template_deleted"] = "template_deleted"
    job_id: str | None = None
    template_id: str


class TemplatesReset(BaseModel):
    """Templates reset response."""

    type: Literal["templates_reset"] = "templates_reset"
    job_id: str | None = None
    count: int = 0


class ModelInfo(BaseModel):
    """Information about an available model."""

    id: str
    type: Literal["stt", "diarization", "llm", "ner"]
    name: str
    backend: str
    size_mb: int | None = None


class ModelsList(BaseModel):
    """List of available models response."""

    type: Literal["models_list"] = "models_list"
    job_id: str | None = None
    models: list[ModelInfo]


class CancelAck(BaseModel):
    """Cancel acknowledgment response."""

    type: Literal["cancel_ack"] = "cancel_ack"
    job_id: str
    cancelled: bool


class MeetingInfo(BaseModel):
    """Basic meeting information."""

    meeting_id: str
    title: str
    created_at: str
    duration_seconds: float | None = None
    is_anonymised: bool = False
    has_summary: bool = False


class MeetingsList(BaseModel):
    """List of meetings response."""

    type: Literal["meetings_list"] = "meetings_list"
    job_id: str | None = None
    meetings: list[MeetingInfo]
    total: int


class SpeakerInfo(BaseModel):
    """Per-meeting speaker entry."""

    id: str
    label: str | None = None


class MeetingDetail(BaseModel):
    """Detailed meeting information response."""

    type: Literal["meeting_detail"] = "meeting_detail"
    job_id: str | None = None
    meeting: MeetingInfo
    transcript: str | None = None
    transcript_words: list[Word] = []
    summaries: list[dict[str, Any]] = []
    audio_path: str | None = None
    speakers: list[SpeakerInfo] = []


class MeetingCreated(BaseModel):
    """Acknowledgement that a new meeting row was inserted."""

    type: Literal["meeting_created"] = "meeting_created"
    job_id: str | None = None
    meeting_id: str


class MeetingDeleted(BaseModel):
    """Acknowledgement that a meeting was deleted."""

    type: Literal["meeting_deleted"] = "meeting_deleted"
    job_id: str | None = None
    meeting_id: str


class SettingsUpdated(BaseModel):
    """Acknowledgement that settings were updated."""

    type: Literal["settings_updated"] = "settings_updated"
    job_id: str | None = None
    applied: list[str]


class SearchHit(BaseModel):
    """A search result hit."""

    meeting_id: str
    type: Literal["transcript", "summary"]
    snippet: str
    rank: float


class SearchResults(BaseModel):
    """Search results response."""

    type: Literal["search_results"] = "search_results"
    job_id: str | None = None
    query: str
    hits: list[SearchHit]


class ExportComplete(BaseModel):
    """Export complete response."""

    type: Literal["export_complete"] = "export_complete"
    job_id: str | None = None
    path: str


class UpdateTranscriptWordComplete(BaseModel):
    """Transcript word edit persisted response."""

    type: Literal["update_transcript_word_complete"] = "update_transcript_word_complete"
    job_id: str | None = None
    meeting_id: str
    word_index: int
    new_text: str


class UpdateSpeakerLabelComplete(BaseModel):
    """Speaker label rename persisted response."""

    type: Literal["update_speaker_label_complete"] = "update_speaker_label_complete"
    job_id: str | None = None
    meeting_id: str
    speaker_id: str
    label: str | None = None


class AuditEntry(BaseModel):
    """A single audit log entry."""

    id: int
    timestamp: str
    event_type: str
    meeting_id: str | None = None
    user: str
    details: dict[str, Any] = Field(default_factory=dict)


class AuditList(BaseModel):
    """Audit log query response."""

    type: Literal["audit_list"] = "audit_list"
    job_id: str | None = None
    entries: list[AuditEntry]
    total: int


class OllamaListModelsResponse(BaseModel):
    """Ollama models list response."""

    type: Literal["ollama_list_models_response"] = "ollama_list_models_response"
    job_id: str | None = None
    models: list[dict[str, Any]]


class OllamaPullProgress(BaseModel):
    """Ollama pull progress event."""

    type: Literal["ollama_pull_progress"] = "ollama_pull_progress"
    job_id: str | None = None
    request_id: str
    status: str
    completed: int | None = None
    total: int | None = None


class OllamaPullComplete(BaseModel):
    """Ollama pull complete response."""

    type: Literal["ollama_pull_complete"] = "ollama_pull_complete"
    job_id: str | None = None
    request_id: str
    model: str


class TranscribeStreamPartial(BaseModel):
    """Partial streaming transcription result."""

    type: Literal["transcribe_stream_partial"] = "transcribe_stream_partial"
    job_id: str | None = None
    request_id: str
    words: list[dict[str, Any]]


class TranscribeStreamComplete(BaseModel):
    """Final streaming transcription result."""

    type: Literal["transcribe_stream_complete"] = "transcribe_stream_complete"
    job_id: str | None = None
    request_id: str
    words: list[dict[str, Any]]


class TranscribeWindowRequest(BaseModel):
    """Transcribe a slice of a growing WAV file (single-shot, no DB persist).

    Used by the live-transcript polling loop on the Rust side to peek at the
    last N seconds of audio while recording continues. The handler does not
    write to the database or update meeting state — each call is ephemeral.
    """

    type: Literal["transcribe_window"] = "transcribe_window"
    job_id: str | None = None
    request_id: str
    file_path: str
    window_s: float = 8.0
    language: str = "en"
    stt_backend: Literal["whisper", "parakeet"] = "parakeet"


class TranscribeWindowResult(BaseModel):
    """Ephemeral transcript window — partial preview, never persisted."""

    type: Literal["transcribe_window_result"] = "transcribe_window_result"
    job_id: str | None = None
    request_id: str
    words: list[dict[str, Any]]
    window_start_s: float = 0.0


class PrefetchModelRequest(BaseModel):
    """Eagerly download/load a model so the first real call is fast.

    `kind` selects which subsystem to warm up: STT (mlx-whisper or parakeet),
    diarization (pyannote), NER (gliner), or the summariser's GGUF. The handler
    performs whatever minimal load triggers the HuggingFace cache populate,
    then returns.

    `llm` is the odd one out: it downloads a single multi-gigabyte blob and
    loads nothing, because the weights are read by `llama-server`, not by this
    process.
    """

    type: Literal["prefetch_model"] = "prefetch_model"
    job_id: str | None = None
    request_id: str
    kind: Literal["stt_whisper", "stt_parakeet", "diarization", "ner", "llm"]


class PrefetchModelProgress(BaseModel):
    """Byte-level progress event during model prefetch."""

    type: Literal["prefetch_model_progress"] = "prefetch_model_progress"
    request_id: str | None = None
    job_id: str | None = None
    kind: str  # "stt_whisper" | "stt_parakeet" | "diarization" | "ner" | "llm"
    completed: int | None  # bytes; may be None during initial setup
    total: int | None  # bytes
    file: str | None  # filename being downloaded
    status: str  # e.g. "downloading", "resolved-from-cache", "starting", "done"


class PrefetchModelResult(BaseModel):
    """Prefetch finished. `ok=False` means the model could not be loaded."""

    type: Literal["prefetch_model_result"] = "prefetch_model_result"
    job_id: str | None = None
    request_id: str
    kind: str
    ok: bool
    message: str = ""


class ProbeModelsRequest(BaseModel):
    """Pure import probe: try `import <module>` for each ML dependency without
    triggering any network/download. Used by the bundle smoke test to verify
    PyInstaller actually collected every transitive dep — the class of bug that
    surfaces as "X not installed" in production despite `--collect-all X`.
    """

    type: Literal["probe_models"] = "probe_models"
    job_id: str | None = None
    request_id: str


class ProbeModelsResult(BaseModel):
    type: Literal["probe_models_result"] = "probe_models_result"
    job_id: str | None = None
    request_id: str
    # name -> (ok, error_message_if_any)
    modules: dict[str, dict[str, str | bool]]
    all_ok: bool


class ModelInstalledRequest(BaseModel):
    """Check if a model is installed on disk (HuggingFace cache or Ollama)."""

    type: Literal["model_installed"] = "model_installed"
    job_id: str | None = None
    kind: Literal[
        "stt_whisper", "stt_parakeet", "diarization", "ner", "ollama", "llm_mlx_lm", "llm"
    ]
    model_id: str | None = None  # optional override; if None, use get_settings().<kind>_model


class ModelInstalledResult(BaseModel):
    """Disk-truth result: is the model actually present?"""

    type: Literal["model_installed_result"] = "model_installed_result"
    job_id: str | None = None
    kind: str
    model_id: str
    installed: bool
    path: str | None = None
    size_bytes: int | None = None  # approximate; sum of files in cache dir


# Event messages
class Progress(BaseModel):
    """Progress event."""

    type: Literal["progress"] = "progress"
    job_id: str | None = None
    percent: float
    message: str = ""


class TokenStream(BaseModel):
    """Token streaming event."""

    type: Literal["token_stream"] = "token_stream"
    job_id: str | None = None
    token: str


class ErrorEvent(BaseModel):
    """Error event with structured error code."""

    type: Literal["error"] = "error"
    job_id: str | None = None
    error_code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


# Union types
IncomingMessage = Annotated[
    Union[
        Ping,
        TranscribeRequest,
        DiarizeRequest,
        AlignRequest,
        SummarizeRequest,
        AnonymizeRequest,
        ListTemplatesRequest,
        GetTemplateRequest,
        SaveTemplateRequest,
        DeleteTemplateRequest,
        ResetTemplatesRequest,
        ListModelsRequest,
        CancelRequest,
        ListMeetingsRequest,
        GetMeetingRequest,
        CreateMeetingRequest,
        DeleteMeetingRequest,
        UpdateSettingsRequest,
        SearchRequest,
        ExportRequest,
        UpdateTranscriptWordRequest,
        UpdateSpeakerLabelRequest,
        AuditQueryRequest,
        OllamaListModelsRequest,
        OllamaPullRequest,
        TranscribeStreamStart,
        TranscribeStreamChunk,
        TranscribeStreamStop,
        TranscribeWindowRequest,
        PrefetchModelRequest,
        ProbeModelsRequest,
        ModelInstalledRequest,
    ],
    Field(discriminator="type"),
]

OutgoingMessage = Annotated[
    Union[
        Pong,
        TranscribeComplete,
        DiarizeComplete,
        AlignComplete,
        SummarizeComplete,
        AnonymizeComplete,
        TemplatesList,
        TemplateDetail,
        TemplatesSaved,
        TemplateDeleted,
        TemplatesReset,
        ModelsList,
        CancelAck,
        MeetingsList,
        MeetingDetail,
        MeetingCreated,
        MeetingDeleted,
        SettingsUpdated,
        SearchResults,
        ExportComplete,
        UpdateTranscriptWordComplete,
        UpdateSpeakerLabelComplete,
        AuditList,
        Progress,
        TokenStream,
        ErrorEvent,
        OllamaListModelsResponse,
        OllamaPullProgress,
        OllamaPullComplete,
        TranscribeStreamPartial,
        TranscribeStreamComplete,
        TranscribeWindowResult,
        PrefetchModelProgress,
        PrefetchModelResult,
        ProbeModelsResult,
        ModelInstalledResult,
    ],
    Field(discriminator="type"),
]
