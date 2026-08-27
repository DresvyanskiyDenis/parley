"""Integration tests for sidecar IPC dispatch and handlers.

Tests drive the dispatcher → handler flow with real Pydantic message objects
and collect events to verify behavior. ML dependencies are monkeypatched at
the handler module import site.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from stenopad.audit.logger import AuditLogger
from stenopad.models.messages import (
    AlignRequest,
    AnonymizeComplete,
    AnonymizeRequest,
    AuditList,
    AuditQueryRequest,
    CancelAck,
    CancelRequest,
    DeleteTemplateRequest,
    DiarSegment,
    ExportComplete,
    ExportRequest,
    GetMeetingRequest,
    GetTemplateRequest,
    ListMeetingsRequest,
    ListModelsRequest,
    ListTemplatesRequest,
    MeetingDetail,
    MeetingsList,
    ModelsList,
    OutgoingMessage,
    Ping,
    Pong,
    ResetTemplatesRequest,
    SaveTemplateRequest,
    SearchRequest,
    SearchResults,
    SummarizeComplete,
    SummarizeRequest,
    Template,
    TemplateDeleted,
    TemplateDetail,
    TemplatesList,
    TemplatesReset,
    TemplatesSaved,
    TokenStream,
    TranscribeRequest,
    TranscribeStreamChunk,
    TranscribeStreamStart,
    TranscribeStreamStop,
    Word,
)
from stenopad.sidecar.dispatcher import Dispatcher
from stenopad.sidecar.jobs import JobManager
from stenopad.storage.db import Database
from stenopad.templates import TemplateManager


@pytest.fixture
def dispatcher(tmp_db: Database) -> Dispatcher:
    """Create a dispatcher with temp DB."""
    audit = AuditLogger(tmp_db)
    jobs = JobManager()
    return Dispatcher(tmp_db, audit, jobs)


@pytest.fixture
def events() -> list[OutgoingMessage]:
    """Event collector."""
    return []


async def send_factory(events: list[OutgoingMessage]) -> Any:
    """Create a send callback that collects events."""

    async def send(msg: OutgoingMessage) -> None:
        events.append(msg)

    return send


# ============================================================================
# Basic dispatch tests
# ============================================================================


async def test_ping_pong(dispatcher: Dispatcher, events: list[OutgoingMessage]) -> None:
    """Ping returns Pong."""
    send = await send_factory(events)
    request = Ping(job_id="test-job")

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert isinstance(events[0], Pong)
    assert events[0].job_id == "test-job"


# ============================================================================
# Meeting/Library tests
# ============================================================================


async def test_list_meetings_empty(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """ListMeetings with empty DB returns empty list."""
    send = await send_factory(events)
    request = ListMeetingsRequest(job_id="test-job", limit=10, offset=0)

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert isinstance(events[0], MeetingsList)
    assert events[0].meetings == []
    assert events[0].total == 0


async def test_list_meetings_with_data(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """ListMeetings returns seeded meetings."""
    # Seed data
    await tmp_db.create_meeting("meeting-1", "First Meeting")
    await tmp_db.create_meeting("meeting-2", "Second Meeting")

    send = await send_factory(events)
    request = ListMeetingsRequest(job_id="test-job", limit=10, offset=0)

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert isinstance(events[0], MeetingsList)
    assert len(events[0].meetings) == 2
    assert events[0].total == 2
    assert events[0].meetings[0].title in ["First Meeting", "Second Meeting"]


async def test_get_meeting_found(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """GetMeeting returns meeting detail when found."""
    await tmp_db.create_meeting("meeting-1", "Test Meeting")
    await tmp_db.create_transcript("t-1", "meeting-1", "Hello world", language="en")

    send = await send_factory(events)
    request = GetMeetingRequest(job_id="test-job", meeting_id="meeting-1")

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert isinstance(events[0], MeetingDetail)
    assert events[0].meeting.meeting_id == "meeting-1"
    assert events[0].transcript == "Hello world"


async def test_get_meeting_not_found(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """GetMeeting returns error when meeting doesn't exist."""
    send = await send_factory(events)
    request = GetMeetingRequest(job_id="test-job", meeting_id="nonexistent")

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    # ErrorEvent has type="error"
    assert events[0].type == "error"
    assert "MEETING_NOT_FOUND" in getattr(events[0], "error_code", "")


# ============================================================================
# Search tests
# ============================================================================


async def test_search_hit(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """Search returns hits with highlight markers."""
    await tmp_db.create_meeting("meeting-1", "Test Meeting")
    await tmp_db.create_transcript("t-1", "meeting-1", "Hello world test content", language="en")

    send = await send_factory(events)
    request = SearchRequest(job_id="test-job", query="world", limit=20)

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert isinstance(events[0], SearchResults)
    assert events[0].query == "world"
    assert len(events[0].hits) > 0
    assert events[0].hits[0].meeting_id == "meeting-1"


async def test_search_no_hit(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """Search with no match returns empty results."""
    await tmp_db.create_meeting("meeting-1", "Test Meeting")
    await tmp_db.create_transcript("t-1", "meeting-1", "Hello world", language="en")

    send = await send_factory(events)
    request = SearchRequest(job_id="test-job", query="nonexistent", limit=20)

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert isinstance(events[0], SearchResults)
    assert len(events[0].hits) == 0


# ============================================================================
# Template management tests
# ============================================================================


async def test_list_templates_builtins(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """ListTemplates returns builtins after bootstrap."""
    manager = TemplateManager(tmp_db)
    await manager.seed_builtins_if_empty()

    send = await send_factory(events)
    request = ListTemplatesRequest(job_id="test-job")

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert isinstance(events[0], TemplatesList)
    # 2 built-in templates (standard-minutes, action-items-only) per UX decision 2026-05-18.
    assert len(events[0].templates) == 2


async def test_get_template_found(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """GetTemplate returns template when found."""
    manager = TemplateManager(tmp_db)
    await manager.seed_builtins_if_empty()
    # Use a known builtin template ID
    template = (await manager.list())[0]

    send = await send_factory(events)
    request = GetTemplateRequest(job_id="test-job", template_id=template.id)

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert isinstance(events[0], TemplateDetail)
    assert events[0].template.id == template.id


async def test_get_template_not_found(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """GetTemplate returns error when template doesn't exist."""
    send = await send_factory(events)
    request = GetTemplateRequest(job_id="test-job", template_id="nonexistent")

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert events[0].type == "error"
    assert "TEMPLATE_NOT_FOUND" in getattr(events[0], "error_code", "")


async def test_save_template_new(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """SaveTemplate creates new user template."""
    send = await send_factory(events)
    template = Template(
        id="custom-1",
        name="Custom Template",
        description="Test custom",
        system_prompt="Summarize: {{transcript}}",
        language="en",
        is_builtin=False,
    )
    request = SaveTemplateRequest(job_id="test-job", template=template)

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert isinstance(events[0], TemplatesSaved)
    assert events[0].template_id == "custom-1"

    # Verify saved
    saved = await TemplateManager(tmp_db).get("custom-1")
    assert saved is not None
    assert saved.name == "Custom Template"


async def test_save_template_update_existing(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """SaveTemplate updates existing template."""
    # Create initial
    manager = TemplateManager(tmp_db)
    initial = Template(
        id="custom-1",
        name="Initial",
        description="",
        system_prompt="Original",
        language="en",
        is_builtin=False,
    )
    await manager.save(initial)

    # Update
    send = await send_factory(events)
    updated = Template(
        id="custom-1",
        name="Updated",
        description="Changed",
        system_prompt="New prompt",
        language="en",
        is_builtin=False,
    )
    request = SaveTemplateRequest(job_id="test-job", template=updated)

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert isinstance(events[0], TemplatesSaved)

    # Verify updated
    saved = await manager.get("custom-1")
    assert saved is not None
    assert saved.name == "Updated"
    assert saved.system_prompt == "New prompt"


async def test_delete_template_user_ok(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """DeleteTemplate succeeds for user templates."""
    manager = TemplateManager(tmp_db)
    template = Template(
        id="custom-1",
        name="Custom",
        description="",
        system_prompt="Test",
        language="en",
        is_builtin=False,
    )
    await manager.save(template)

    send = await send_factory(events)
    request = DeleteTemplateRequest(job_id="test-job", template_id="custom-1")

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert isinstance(events[0], TemplateDeleted)
    assert events[0].template_id == "custom-1"

    # Verify deleted
    deleted = await manager.get("custom-1")
    assert deleted is None


async def test_delete_template_builtin_allowed(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """DeleteTemplate succeeds for built-ins — UX decision 2026-05-18 makes them editable."""
    manager = TemplateManager(tmp_db)
    await manager.seed_builtins_if_empty()
    builtin = (await manager.list())[0]
    assert builtin.is_builtin

    send = await send_factory(events)
    request = DeleteTemplateRequest(job_id="test-job", template_id=builtin.id)

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert events[0].type != "error"
    assert await manager.get(builtin.id) is None


async def test_reset_templates(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """ResetTemplates restores builtins."""
    send = await send_factory(events)
    request = ResetTemplatesRequest(job_id="test-job")

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert isinstance(events[0], TemplatesReset)
    assert events[0].count == 2  # 2 built-in templates (standard-minutes, action-items-only)


# ============================================================================
# Summarize tests
# ============================================================================


async def test_summarize_with_mock_backend(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage], monkeypatch: Any
) -> None:
    """Summarize with MockBackend emits TokenStream then SummarizeComplete."""
    # Patch the backend resolution
    from stenopad.summarize.mock import MockBackend

    def mock_get_backend(name: str, **kwargs: Any) -> MockBackend:
        return MockBackend()

    monkeypatch.setattr("stenopad.sidecar.handlers.get_backend", mock_get_backend)

    # Seed a template
    manager = TemplateManager(tmp_db)
    await manager.seed_builtins_if_empty()
    template = (await manager.list())[0]

    await tmp_db.create_meeting("meeting-1", "Test Meeting")

    send = await send_factory(events)
    request = SummarizeRequest(
        job_id="test-job",
        meeting_id="meeting-1",
        template_id=template.id,
        text="This is a test transcript.",
        language="en",
    )

    await dispatcher.dispatch(request, send)

    # Should have TokenStream events followed by SummarizeComplete
    assert len(events) > 1
    token_events = [e for e in events if isinstance(e, TokenStream)]
    complete_events = [e for e in events if isinstance(e, SummarizeComplete)]

    assert len(token_events) == 5  # MockBackend emits 5 tokens
    assert len(complete_events) == 1
    assert complete_events[0].summary == "Mock summary of meeting."
    assert complete_events[0].backend == "mock"


# ============================================================================
# Anonymize tests
# ============================================================================


async def test_anonymize_with_mock_gliner(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage], monkeypatch: Any
) -> None:
    """Anonymize with monkeypatched GLiNER replaces entities."""
    from stenopad.ner.gliner import Entity

    # Mock GLiNERDetector at import site
    class MockGLiNERDetector:
        def __init__(self, model_id: str, threshold: float = 0.5) -> None:
            pass

        async def detect_pii(self, text: str) -> list[Entity]:
            # Return mock entity: "John" at position 6-10 as PERSON
            if "John" in text:
                idx = text.index("John")
                return [
                    Entity(text="John", start_char=idx, end_char=idx + 4, label="person", score=1.0)
                ]
            return []

    monkeypatch.setattr("stenopad.sidecar.handlers.GLiNERDetector", MockGLiNERDetector)

    # Mock LLMVerifier to be None (optional)
    monkeypatch.setattr("stenopad.sidecar.handlers.LLMVerifier", lambda *args: None)

    # Patch get_backend to avoid real backend initialization
    def mock_get_backend(name: str, **kwargs: Any) -> Any:
        from stenopad.summarize.mock import MockBackend

        return MockBackend()

    monkeypatch.setattr("stenopad.sidecar.handlers.get_backend", mock_get_backend)

    send = await send_factory(events)
    words = [
        Word(text="Hello", start=0.0, end=0.5),
        Word(text="John", start=0.5, end=1.0),
        Word(text="Doe", start=1.0, end=1.5),
    ]
    request = AnonymizeRequest(job_id="test-job", words=words, text="Hello John Doe")

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert isinstance(events[0], AnonymizeComplete)
    # The redacted text should have replaced entity
    assert "John" not in events[0].text or "[PERSON" in events[0].text


# ============================================================================
# Transcribe tests
# ============================================================================


async def test_transcribe_missing_audio(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """Transcribe with missing audio file returns AUDIO_NOT_FOUND error."""
    send = await send_factory(events)
    request = TranscribeRequest(
        job_id="test-job",
        audio_path="/tmp/nonexistent-audio-file.wav",
        meeting_id="meeting-1",
        language="en",
    )

    await dispatcher.dispatch(request, send)

    # Expect error
    assert len(events) >= 1
    error_events = [e for e in events if e.type == "error"]
    assert len(error_events) == 1
    assert "AUDIO_NOT_FOUND" in getattr(error_events[0], "error_code", "")


async def test_transcribe_with_mock_whisper(
    dispatcher: Dispatcher,
    tmp_db: Database,
    events: list[OutgoingMessage],
    monkeypatch: Any,
    tmp_path: Path,
) -> None:
    """Transcribe with monkeypatched whisper returns TranscribeComplete."""

    # Create a real audio file (empty is fine for mock)
    audio_file = tmp_path / "test.wav"
    audio_file.write_bytes(b"RIFF" + b"\x00" * 40)  # Minimal WAV header

    # Mock WhisperTranscriber
    class MockWhisperTranscriber:
        def __init__(self, model_id: str, vocab: list[str]) -> None:
            pass

        async def transcribe(
            self,
            audio_path: Path,
            language: str,
            vocab_boost: list[str],
            on_progress: Any = None,
        ) -> dict[str, Any]:
            # Emit progress
            if on_progress:
                await on_progress(50.0, "processing")
            return {
                "words": [
                    Word(text="Hello", start=0.0, end=0.5),
                    Word(text="world", start=0.5, end=1.0),
                ],
                "language": "en",
            }

    monkeypatch.setattr("stenopad.sidecar.handlers.WhisperTranscriber", MockWhisperTranscriber)

    await tmp_db.create_meeting("meeting-1", "Test Meeting")

    send = await send_factory(events)
    request = TranscribeRequest(
        job_id="test-job",
        audio_path=str(audio_file),
        meeting_id="meeting-1",
        language="en",
    )

    await dispatcher.dispatch(request, send)

    # Should have Progress + TranscribeComplete
    assert len(events) >= 1
    complete = [e for e in events if e.type == "transcribe_complete"]
    assert len(complete) == 1
    assert len(complete[0].words) == 2  # type: ignore[attr-defined]
    assert complete[0].words[0].text == "Hello"  # type: ignore[attr-defined]


# ============================================================================
# Diarize tests
# ============================================================================


async def test_diarize_auth_error(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage], monkeypatch: Any
) -> None:
    """Diarize with HF auth error returns AUTH_REQUIRED error."""
    from stenopad.diarization import DiarizationAuthError

    # Mock PyannoteDiarizer to raise auth error
    class MockDiarizer:
        def __init__(self, model_id: str, hf_token: str | None = None) -> None:
            raise DiarizationAuthError("HF token required")

    monkeypatch.setattr("stenopad.sidecar.handlers.PyannoteDiarizer", MockDiarizer)

    send = await send_factory(events)

    # Use DiarizeRequest (TranscribeRequest path not exercised here)
    from stenopad.models.messages import DiarizeRequest

    diarize_req = DiarizeRequest(
        job_id="test-job",
        audio_path="/tmp/test.wav",
        meeting_id="meeting-1",
    )

    await dispatcher.dispatch(diarize_req, send)

    assert len(events) >= 1
    error_events = [e for e in events if e.type == "error"]
    assert len(error_events) == 1
    assert "AUTH_REQUIRED" in getattr(error_events[0], "error_code", "")


# ============================================================================
# Align tests
# ============================================================================


async def test_align_segments(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """Align merges words with diarization speakers."""
    send = await send_factory(events)
    words = [
        Word(text="Hello", start=0.0, end=0.5),
        Word(text="world", start=0.5, end=1.0),
        Word(text="test", start=1.5, end=2.0),
    ]
    segments = [
        DiarSegment(start=0.0, end=1.0, speaker_id="SPEAKER_0"),
        DiarSegment(start=1.5, end=2.5, speaker_id="SPEAKER_1"),
    ]
    request = AlignRequest(job_id="test-job", words=words, segments=segments)

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert events[0].type == "align_complete"
    aligned_words = events[0].words  # type: ignore[attr-defined]
    assert len(aligned_words) == 3
    assert aligned_words[0].speaker == "SPEAKER_0"
    assert aligned_words[2].speaker == "SPEAKER_1"


# ============================================================================
# Export tests
# ============================================================================


async def test_export_markdown(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage], tmp_path: Path
) -> None:
    """Export markdown format creates file."""
    # Seed meeting + summary
    await tmp_db.create_meeting("meeting-1", "Test Meeting")
    await tmp_db.create_transcript("t-1", "meeting-1", "Hello world", language="en")

    send = await send_factory(events)
    request = ExportRequest(
        job_id="test-job",
        meeting_id="meeting-1",
        format="markdown",
    )

    # Monkeypatch export_dir to tmp_path

    monkeypatch_settings = type("Settings", (), {"export_dir": tmp_path})()

    import stenopad.sidecar.handlers as handlers_mod

    original_settings = handlers_mod._SETTINGS
    handlers_mod._SETTINGS = monkeypatch_settings

    try:
        await dispatcher.dispatch(request, send)
    finally:
        handlers_mod._SETTINGS = original_settings

    assert len(events) == 1
    assert isinstance(events[0], ExportComplete)
    assert events[0].path.endswith(".md")


async def test_export_text(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage], tmp_path: Path
) -> None:
    """Export text format creates file."""
    await tmp_db.create_meeting("meeting-1", "Test Meeting")
    await tmp_db.create_transcript("t-1", "meeting-1", "Hello world", language="en")

    send = await send_factory(events)
    request = ExportRequest(
        job_id="test-job",
        meeting_id="meeting-1",
        format="text",
    )

    import stenopad.sidecar.handlers as handlers_mod

    monkeypatch_settings = type("Settings", (), {"export_dir": tmp_path})()
    original_settings = handlers_mod._SETTINGS
    handlers_mod._SETTINGS = monkeypatch_settings

    try:
        await dispatcher.dispatch(request, send)
    finally:
        handlers_mod._SETTINGS = original_settings

    assert len(events) == 1
    assert isinstance(events[0], ExportComplete)
    assert events[0].path.endswith(".txt")


async def test_export_docx(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage], tmp_path: Path
) -> None:
    """Export docx format creates file."""
    await tmp_db.create_meeting("meeting-1", "Test Meeting")
    await tmp_db.create_transcript("t-1", "meeting-1", "Hello world", language="en")

    send = await send_factory(events)
    request = ExportRequest(
        job_id="test-job",
        meeting_id="meeting-1",
        format="docx",
    )

    import stenopad.sidecar.handlers as handlers_mod

    monkeypatch_settings = type("Settings", (), {"export_dir": tmp_path})()
    original_settings = handlers_mod._SETTINGS
    handlers_mod._SETTINGS = monkeypatch_settings

    try:
        await dispatcher.dispatch(request, send)
    finally:
        handlers_mod._SETTINGS = original_settings

    assert len(events) == 1
    assert isinstance(events[0], ExportComplete)
    assert events[0].path.endswith(".docx")


@pytest.mark.skip(reason="weasyprint deps may be missing")
async def test_export_pdf(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage], tmp_path: Path
) -> None:
    """Export pdf format (skipped if weasyprint missing)."""
    pytest.importorskip("weasyprint")

    await tmp_db.create_meeting("meeting-1", "Test Meeting")
    await tmp_db.create_transcript("t-1", "meeting-1", "Hello world", language="en")

    send = await send_factory(events)
    request = ExportRequest(
        job_id="test-job",
        meeting_id="meeting-1",
        format="pdf",
    )

    import stenopad.sidecar.handlers as handlers_mod

    monkeypatch_settings = type("Settings", (), {"export_dir": tmp_path})()
    original_settings = handlers_mod._SETTINGS
    handlers_mod._SETTINGS = monkeypatch_settings

    try:
        await dispatcher.dispatch(request, send)
    finally:
        handlers_mod._SETTINGS = original_settings

    assert len(events) == 1
    assert isinstance(events[0], ExportComplete)
    assert events[0].path.endswith(".pdf")


# ============================================================================
# Audit query tests
# ============================================================================


async def test_audit_query(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """AuditQuery returns seeded entries."""
    # Create meeting first (foreign key constraint)
    await tmp_db.create_meeting("meeting-1", "Test Meeting")

    # Seed audit entries
    await tmp_db.add_audit_log(
        event_type="transcribe",
        user="test-user",
        meeting_id="meeting-1",
        details={"test": "data"},
    )

    send = await send_factory(events)
    request = AuditQueryRequest(
        job_id="test-job",
        limit=100,
        offset=0,
    )

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert isinstance(events[0], AuditList)
    assert len(events[0].entries) == 1
    assert events[0].entries[0].event_type == "transcribe"


# ============================================================================
# List models tests
# ============================================================================


async def test_list_models(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """ListModels returns hardcoded model list."""
    send = await send_factory(events)
    request = ListModelsRequest(job_id="test-job")

    await dispatcher.dispatch(request, send)

    assert len(events) == 1
    assert isinstance(events[0], ModelsList)
    assert len(events[0].models) == 5  # hardcoded in handlers


# ============================================================================
# Cancel tests
# ============================================================================


async def test_cancel_long_job(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage], monkeypatch: Any
) -> None:
    """Cancel sent during long summarize stops cleanly."""
    # Patch summarize backend to yield slowly
    from stenopad.summarize.mock import MockBackend

    class SlowMockBackend(MockBackend):
        async def generate_stream(self, model_id: str, prompt: str, params: Any) -> Any:
            for i in range(100):
                await asyncio.sleep(0.01)
                yield f"token{i} "

    def mock_get_backend(name: str, **kwargs: Any) -> SlowMockBackend:
        return SlowMockBackend()

    monkeypatch.setattr("stenopad.sidecar.handlers.get_backend", mock_get_backend)

    manager = TemplateManager(tmp_db)
    await manager.seed_builtins_if_empty()
    template = (await manager.list())[0]

    await tmp_db.create_meeting("meeting-1", "Test Meeting")

    send = await send_factory(events)
    summarize_req = SummarizeRequest(
        job_id="cancel-test",
        meeting_id="meeting-1",
        template_id=template.id,
        text="Long test text",
        language="en",
    )

    # Start summarize in background
    summarize_task = asyncio.create_task(dispatcher.dispatch(summarize_req, send))

    # Wait a bit then cancel
    await asyncio.sleep(0.05)
    cancel_req = CancelRequest(job_id="cancel-test")
    await dispatcher.dispatch(cancel_req, send)

    # Wait for summarize to finish
    await summarize_task

    # Should have CancelAck
    cancel_acks = [e for e in events if isinstance(e, CancelAck)]
    assert len(cancel_acks) == 1
    assert cancel_acks[0].cancelled is True


# ============================================================================
# Job manager tests
# ============================================================================


async def test_job_manager_cancel_nonexistent(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """Cancel nonexistent job returns false."""
    send = await send_factory(events)
    cancel_req = CancelRequest(job_id="nonexistent-job")

    await dispatcher.dispatch(cancel_req, send)

    # Should have CancelAck with cancelled=False
    assert len(events) == 1
    assert isinstance(events[0], CancelAck)
    assert events[0].cancelled is False


async def test_job_manager_is_cancelled_nonexistent() -> None:
    """is_cancelled returns False for nonexistent job."""
    jobs = JobManager()
    assert jobs.is_cancelled("nonexistent") is False


# ============================================================================
# Unknown message type test
# ============================================================================


async def test_unknown_message_type(
    dispatcher: Dispatcher, tmp_db: Database, events: list[OutgoingMessage]
) -> None:
    """Unknown message type raises ValueError in dispatcher."""
    # Create a fake request that bypasses Pydantic validation
    # We can't directly create an invalid discriminated union, so we test the dispatcher's
    # fallback error handling via a malformed request object
    # Since dispatcher.dispatch signature expects IncomingMessage, we need to test
    # the else branch indirectly by mocking the isinstance checks

    send = await send_factory(events)

    # Create a minimal object that will pass through all isinstance checks as False
    class UnknownRequest:
        type = "unknown_type"
        job_id = "test-job"

    # This will hit the ValueError in dispatcher.py line 84
    await dispatcher.dispatch(UnknownRequest(), send)  # type: ignore[arg-type]

    # Should emit ErrorEvent with DISPATCH_ERROR
    assert len(events) == 1
    assert events[0].type == "error"
    assert getattr(events[0], "error_code", "") == "DISPATCH_ERROR"
    assert "Unknown request type" in getattr(events[0], "message", "")


# ============================================================================
# Streaming transcription IPC tests
# ============================================================================


async def test_transcribe_stream_start(
    dispatcher: Dispatcher, events: list[OutgoingMessage], monkeypatch: Any
) -> None:
    """Test starting a streaming transcription session."""
    from unittest.mock import AsyncMock, MagicMock

    # Mock ParakeetTranscriber
    mock_transcriber = MagicMock()
    mock_transcriber.transcribe_stream = AsyncMock(return_value={"words": [], "language": "en"})

    def mock_parakeet_init(model_id: str):
        return mock_transcriber

    import stenopad.sidecar.handlers as handlers_module

    monkeypatch.setattr(handlers_module, "ParakeetTranscriber", mock_parakeet_init)

    send = await send_factory(events)
    request = TranscribeStreamStart(
        job_id="stream-job", request_id="stream-123", sample_rate=16000, language="en"
    )

    await dispatcher.dispatch(request, send)

    # Should not error out; session is created internally
    # No response message is sent on start, so events should be empty or contain only errors
    assert not any(e.type == "error" for e in events)


async def test_transcribe_stream_chunk(
    dispatcher: Dispatcher, events: list[OutgoingMessage], monkeypatch: Any
) -> None:
    """Test sending audio chunk to streaming session."""
    import base64
    from unittest.mock import AsyncMock, MagicMock

    # Mock ParakeetTranscriber
    mock_transcriber = MagicMock()
    mock_transcriber.transcribe_stream = AsyncMock(return_value={"words": [], "language": "en"})

    def mock_parakeet_init(model_id: str):
        return mock_transcriber

    import stenopad.sidecar.handlers as handlers_module

    monkeypatch.setattr(handlers_module, "ParakeetTranscriber", mock_parakeet_init)

    send = await send_factory(events)

    # Start session first
    start_request = TranscribeStreamStart(
        job_id="stream-job", request_id="stream-456", sample_rate=16000
    )
    await dispatcher.dispatch(start_request, send)

    # Send chunk
    pcm_data = b"\x00\x01\x02\x03"
    chunk_request = TranscribeStreamChunk(
        job_id="stream-job", request_id="stream-456", pcm_b64=base64.b64encode(pcm_data).decode()
    )
    await dispatcher.dispatch(chunk_request, send)

    # Should not error
    assert not any(e.type == "error" for e in events)


async def test_transcribe_stream_stop(
    dispatcher: Dispatcher, events: list[OutgoingMessage], monkeypatch: Any
) -> None:
    """Test stopping streaming session and receiving final result."""
    from unittest.mock import AsyncMock, MagicMock

    from stenopad.models.messages import TranscribeStreamComplete

    # Mock ParakeetTranscriber
    mock_transcriber = MagicMock()
    final_words = [
        Word(text="Hello", start=0.0, end=0.5),
        Word(text="world", start=0.5, end=1.0),
    ]
    mock_transcriber.transcribe_stream = AsyncMock(
        return_value={"words": final_words, "language": "en"}
    )

    def mock_parakeet_init(model_id: str):
        return mock_transcriber

    import stenopad.sidecar.handlers as handlers_module

    monkeypatch.setattr(handlers_module, "ParakeetTranscriber", mock_parakeet_init)

    send = await send_factory(events)

    # Start session
    start_request = TranscribeStreamStart(
        job_id="stream-job", request_id="stream-789", sample_rate=16000
    )
    await dispatcher.dispatch(start_request, send)

    # Stop session
    stop_request = TranscribeStreamStop(job_id="stream-job", request_id="stream-789")
    await dispatcher.dispatch(stop_request, send)

    # Should have TranscribeStreamComplete message
    complete_msgs = [e for e in events if isinstance(e, TranscribeStreamComplete)]
    assert len(complete_msgs) == 1
    assert complete_msgs[0].request_id == "stream-789"
    assert len(complete_msgs[0].words) == 2
    assert complete_msgs[0].words[0]["text"] == "Hello"


# ============================================================================
# Coverage gap fills: prefetch_model, probe_models, transcribe_window,
# ollama_list_models, ollama_pull — every IncomingMessage type must round-trip.
# ============================================================================


async def test_probe_models_all_present(
    dispatcher: Dispatcher,
    events: list[OutgoingMessage],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """probe_models returns a result for every PROBED_MODULES entry."""
    from stenopad.models.messages import ProbeModelsRequest, ProbeModelsResult
    from stenopad.sidecar import _probe

    # Fake every import as a no-op success so we test the dispatch/handler
    # path independent of which ML libs are installed in this venv.
    monkeypatch.setattr(_probe, "importlib", _FakeImportLib(succeed=True))

    send = await send_factory(events)
    await dispatcher.dispatch(
        ProbeModelsRequest(request_id="probe-1"),
        send,
    )

    results = [e for e in events if isinstance(e, ProbeModelsResult)]
    assert len(results) == 1
    res = results[0]
    assert res.request_id == "probe-1"
    assert res.all_ok is True
    assert set(res.modules.keys()) == set(_probe.PROBED_MODULES)
    for info in res.modules.values():
        assert info["ok"] is True
        assert info["error"] == ""


async def test_probe_models_reports_failures(
    dispatcher: Dispatcher,
    events: list[OutgoingMessage],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Failed imports surface with their error message and all_ok=False."""
    from stenopad.models.messages import ProbeModelsRequest, ProbeModelsResult
    from stenopad.sidecar import _probe

    monkeypatch.setattr(
        _probe,
        "importlib",
        _FakeImportLib(
            succeed=False, exc_factory=lambda name: ImportError(f"No module named {name}")
        ),
    )

    send = await send_factory(events)
    await dispatcher.dispatch(
        ProbeModelsRequest(request_id="probe-2"),
        send,
    )

    results = [e for e in events if isinstance(e, ProbeModelsResult)]
    assert len(results) == 1
    res = results[0]
    assert res.all_ok is False
    for name, info in res.modules.items():
        assert info["ok"] is False
        assert "ImportError" in str(info["error"])
        assert name in str(info["error"])


class _FakeImportLib:
    """Minimal stand-in for importlib that we hand to the probe handler.

    We don't monkey-patch importlib globally (it's used everywhere else); we
    just replace the binding the handler imported.
    """

    def __init__(self, succeed: bool, exc_factory=None) -> None:
        self.succeed = succeed
        self.exc_factory = exc_factory

    def import_module(self, name: str):
        if self.succeed:
            return object()
        raise self.exc_factory(name)


async def test_prefetch_model_success(
    dispatcher: Dispatcher,
    events: list[OutgoingMessage],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """prefetch_model stt_whisper triggers WhisperTranscriber._ensure_runtime."""
    from stenopad.models.messages import PrefetchModelRequest, PrefetchModelResult
    from stenopad.sidecar import _prefetch

    calls: list[str] = []

    class FakeWhisper:
        def __init__(self, model_id: str) -> None:
            calls.append(f"whisper:{model_id}")

        async def _ensure_runtime(self, on_progress=None) -> None:
            calls.append("whisper:ensured")

    class FakeParakeet:
        def __init__(self) -> None:
            calls.append("parakeet:init")

        async def _ensure_model(self, on_progress=None) -> None:
            calls.append("parakeet:ensured")

    class FakeDiarizer:
        def __init__(self, model_id: str, hf_token: str | None) -> None:
            calls.append(f"diar:{model_id}")

        async def _ensure_pipeline(self, on_progress=None) -> None:
            calls.append("diar:ensured")

    class FakeGLiNER:
        def __init__(self, model_id: str) -> None:
            calls.append(f"gliner:{model_id}")

        async def _ensure_runtime(self, on_progress=None) -> None:
            calls.append("gliner:ensured")

    monkeypatch.setattr(_prefetch, "WhisperTranscriber", FakeWhisper)
    monkeypatch.setattr(_prefetch, "ParakeetTranscriber", FakeParakeet)
    monkeypatch.setattr(_prefetch, "PyannoteDiarizer", FakeDiarizer)
    monkeypatch.setattr(_prefetch, "GLiNERDetector", FakeGLiNER)

    send = await send_factory(events)
    for kind in ("stt_whisper", "stt_parakeet", "diarization", "ner"):
        events.clear()
        await dispatcher.dispatch(
            PrefetchModelRequest(request_id=f"pf-{kind}", kind=kind),
            send,
        )
        results = [e for e in events if isinstance(e, PrefetchModelResult)]
        assert len(results) == 1, f"no result for {kind}"
        assert results[0].ok is True, f"prefetch failed for {kind}: {results[0].message}"
        assert results[0].kind == kind

    # Each backend init + _ensure_* was called once
    assert "whisper:ensured" in calls
    assert "parakeet:ensured" in calls
    assert "diar:ensured" in calls
    assert "gliner:ensured" in calls


async def test_prefetch_model_surfaces_underlying_error(
    dispatcher: Dispatcher,
    events: list[OutgoingMessage],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When a backend's _ensure_* raises, ok=False and message has the real error."""
    from stenopad.models.messages import PrefetchModelRequest, PrefetchModelResult
    from stenopad.sidecar import _prefetch

    class BrokenWhisper:
        def __init__(self, model_id: str) -> None:
            pass

        async def _ensure_runtime(self, on_progress=None) -> None:
            raise RuntimeError("boom — missing native lib")

    monkeypatch.setattr(_prefetch, "WhisperTranscriber", BrokenWhisper)

    send = await send_factory(events)
    await dispatcher.dispatch(
        PrefetchModelRequest(request_id="pf-broken", kind="stt_whisper"),
        send,
    )

    results = [e for e in events if isinstance(e, PrefetchModelResult)]
    assert len(results) == 1
    assert results[0].ok is False
    assert "boom — missing native lib" in results[0].message
    assert "RuntimeError" in results[0].message


async def test_transcribe_window_returns_words(
    dispatcher: Dispatcher,
    events: list[OutgoingMessage],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """transcribe_window with a real-ish wav path returns a transcribe_window_result."""
    from stenopad.models.messages import (
        TranscribeWindowRequest,
        TranscribeWindowResult,
    )

    # Make a stereo 16 kHz wav big enough that the handler reads from it.
    import wave

    audio_path = tmp_path / "live.wav"
    with wave.open(str(audio_path), "wb") as wav:
        wav.setnchannels(2)  # handler assumes stereo input from Swift
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00\x00\x00" * 16000)  # 1s stereo silence

    # Monkeypatch the transcriber. The handler reads w["text"] / w["start"]
    # / w["end"] from result["words"], so the fake must return dicts.
    import stenopad.sidecar.handlers as handlers_module

    class FakeWhisper:
        def __init__(self, model_id: str, vocab: list[str]) -> None:
            pass

        async def transcribe(self, audio_path, language, vocab_boost=None):
            return {"words": [Word(text="hi", start=0.0, end=0.2)]}

    monkeypatch.setattr(handlers_module, "WhisperTranscriber", FakeWhisper)

    send = await send_factory(events)
    request = TranscribeWindowRequest(
        request_id="tw-1",
        file_path=str(audio_path),
        window_s=1.0,
        language="en",
        stt_backend="whisper",
    )
    await dispatcher.dispatch(request, send)

    results = [e for e in events if isinstance(e, TranscribeWindowResult)]
    assert len(results) == 1
    assert results[0].request_id == "tw-1"
    assert len(results[0].words) == 1
    assert results[0].words[0]["text"] == "hi"


async def test_ollama_list_models_passthrough(
    dispatcher: Dispatcher,
    events: list[OutgoingMessage],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ollama_list_models calls the ollama_admin and emits ollama_list_models_response."""
    from stenopad.models.messages import (
        OllamaListModelsRequest,
        OllamaListModelsResponse,
    )
    from stenopad.summarize import ollama_admin

    async def fake_list_models(host: str):
        return [{"name": "qwen3.5:9b", "size": 0, "modified_at": "2026-01-01"}]

    monkeypatch.setattr(ollama_admin, "list_models", fake_list_models)

    send = await send_factory(events)
    await dispatcher.dispatch(OllamaListModelsRequest(request_id="ol-1"), send)

    results = [e for e in events if isinstance(e, OllamaListModelsResponse)]
    assert len(results) == 1
    assert len(results[0].models) == 1
    assert results[0].models[0]["name"] == "qwen3.5:9b"


async def test_ollama_pull_emits_progress_then_complete(
    dispatcher: Dispatcher,
    events: list[OutgoingMessage],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ollama_pull surfaces a progress stream followed by a complete event."""
    from stenopad.models.messages import (
        OllamaPullComplete,
        OllamaPullProgress,
        OllamaPullRequest,
    )
    from stenopad.summarize import ollama_admin

    async def fake_pull(model: str, host: str):
        for i, status in enumerate(("pulling manifest", "downloading", "verifying")):
            yield {"status": status, "completed": i, "total": 3}

    monkeypatch.setattr(ollama_admin, "pull_model", fake_pull)

    send = await send_factory(events)
    request = OllamaPullRequest(request_id="op-1", job_id="pull-job", model="qwen3.5:9b")
    await dispatcher.dispatch(request, send)

    progress_events = [e for e in events if isinstance(e, OllamaPullProgress)]
    complete_events = [e for e in events if isinstance(e, OllamaPullComplete)]

    assert len(progress_events) >= 1, "expected at least one progress chunk"
    assert len(complete_events) == 1
    assert complete_events[0].request_id == "op-1"
