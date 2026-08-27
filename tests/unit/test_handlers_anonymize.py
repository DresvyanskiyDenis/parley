"""Regression tests for handle_anonymize privacy-path."""

from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from stenopad.audit.logger import AuditLogger
from stenopad.models.messages import AnonymizeRequest, Word
from stenopad.ner.pipeline import AnonymizationResult
from stenopad.sidecar.handlers import handle_anonymize
from stenopad.sidecar.jobs import JobManager
from stenopad.storage.db import Database


@pytest.mark.asyncio
async def test_anonymize_sets_flag_when_redaction_map_non_empty() -> None:
    """When handle_anonymize persists redacted transcript with a non-empty
    redaction_map, it must set is_anonymised=True. Regression for privacy bug
    where the flag was set inside a swallow-all try-except block.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        db = Database(db_path)
        await db.connect()
        await db.apply_schema()

        audit = AuditLogger(db)
        jobs = JobManager()

        meeting_id = "meet-regression-001"
        await db.create_meeting(meeting_id, "Test Meeting")

        # Build anonymize request
        words = [
            Word(text="Alice", start=0.0, end=0.5),
            Word(text="Smith", start=0.5, end=1.0),
        ]

        results: list = []

        async def fake_send(msg):
            results.append(msg)

        request = AnonymizeRequest(
            text="Alice Smith",
            words=words,
            meeting_id=meeting_id,
            language="en",
        )

        # Mock the anonymization pipeline to return a non-empty redaction_map
        mock_result = AnonymizationResult(
            redacted_text="[Person A]",
            redacted_words=[Word(text="[Person A]", start=0.0, end=1.0)],
            redaction_map={"Alice Smith": "[Person A]"},
        )

        with patch("stenopad.sidecar.handlers.AnonymizationPipeline") as MockPipeline:
            mock_pipeline_instance = MagicMock()
            mock_pipeline_instance.anonymize = AsyncMock(return_value=mock_result)
            MockPipeline.return_value = mock_pipeline_instance

            # Also mock GLiNERDetector and LLMVerifier to avoid loading models
            with patch("stenopad.sidecar.handlers.GLiNERDetector"):
                with patch("stenopad.sidecar.handlers.LLMVerifier"):
                    await handle_anonymize(db, audit, request, fake_send, jobs)

        # Verify the response contains the redaction_map
        assert len(results) == 1
        assert results[0].type == "anonymize_complete"
        assert results[0].mapping == {"Alice Smith": "[Person A]"}

        # THE CRITICAL ASSERTION: is_anonymised must be True after anonymize
        # completed with a non-empty redaction_map.
        meeting = await db.get_meeting(meeting_id)
        assert meeting is not None
        assert meeting["is_anonymised"] == 1, (
            f"is_anonymised is {meeting['is_anonymised']!r}, expected 1. "
            "This is a privacy bug: redacted content persisted but flag not set."
        )

        await db.close()


@pytest.mark.asyncio
async def test_anonymize_overwrites_raw_transcript_in_place() -> None:
    """The manual re-anonymise path (transcribe with anonymise=false, then a
    separate anonymize call) must OVERWRITE the existing raw transcript row with
    the redacted text — the raw bytes must never linger on disk. This mirrors the
    exact Tier-2 sidecar-e2e sequence and guards the CLAUDE.md privacy hard
    constraint that handle_anonymize persists the redacted version directly.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        db = Database(db_path)
        await db.connect()
        await db.apply_schema()

        audit = AuditLogger(db)
        jobs = JobManager()

        meeting_id = "meet-regression-002"
        await db.create_meeting(meeting_id, "Test Meeting")

        # Simulate transcribe(anonymise=false): a RAW transcript already on disk.
        raw_text = "Alice Smith works at Acme Corporation"
        await db.create_transcript(
            transcript_id="t-raw-001",
            meeting_id=meeting_id,
            content=raw_text,
            language="en",
            words_json='[{"text": "Alice", "start": 0.0, "end": 0.5}]',
        )

        words = [
            Word(text="Alice", start=0.0, end=0.5),
            Word(text="Smith", start=0.5, end=1.0),
        ]

        results: list = []

        async def fake_send(msg):
            results.append(msg)

        request = AnonymizeRequest(
            text=raw_text,
            words=words,
            meeting_id=meeting_id,
            language="en",
        )

        redacted_text = "[Person A] works at [Organization A]"
        mock_result = AnonymizationResult(
            redacted_text=redacted_text,
            redacted_words=[Word(text="[Person A]", start=0.0, end=1.0)],
            redaction_map={
                "Alice Smith": "[Person A]",
                "Acme Corporation": "[Organization A]",
            },
        )

        with patch("stenopad.sidecar.handlers.AnonymizationPipeline") as MockPipeline:
            mock_pipeline_instance = MagicMock()
            mock_pipeline_instance.anonymize = AsyncMock(return_value=mock_result)
            MockPipeline.return_value = mock_pipeline_instance
            with patch("stenopad.sidecar.handlers.GLiNERDetector"):
                with patch("stenopad.sidecar.handlers.LLMVerifier"):
                    await handle_anonymize(db, audit, request, fake_send, jobs)

        # The persisted transcript MUST now be the redacted text, not the raw —
        # this is the assertion the sidecar-e2e makes (persisted == redacted).
        persisted = await db.get_transcript(meeting_id)
        assert persisted is not None
        assert persisted["content"] == redacted_text, (
            f"persisted transcript is {persisted['content']!r}, expected the "
            f"redacted text {redacted_text!r}. Raw transcript lingered on disk — "
            "privacy violation."
        )
        assert raw_text not in persisted["content"]

        meeting = await db.get_meeting(meeting_id)
        assert meeting is not None
        assert meeting["is_anonymised"] == 1

        await db.close()
