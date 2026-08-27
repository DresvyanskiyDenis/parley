"""Unit tests for anonymization persistence policy."""

from __future__ import annotations

import pytest

from stenopad.models.messages import Word
from stenopad.ner.persistence import AnonymizationViolation, save_anonymized_transcript


class FakeDatabase:
    """Fake database for testing."""

    def __init__(self) -> None:
        self.saved_transcripts: list[dict] = []

    async def add_transcript(
        self,
        meeting_id: str,
        text: str,
        words: list[Word],
        language: str,
        model_id: str,
    ) -> None:
        """Record the call."""
        self.saved_transcripts.append(
            {
                "meeting_id": meeting_id,
                "text": text,
                "words": words,
                "language": language,
                "model_id": model_id,
            }
        )


@pytest.mark.asyncio
async def test_save_anonymized_raises_on_raw_name():
    """Violation raised when a raw name from redaction_map is in redacted text."""
    db = FakeDatabase()
    redaction_map = {"Erik": "[Person A]", "Denis": "[Person B]"}
    # Oops, "Erik" is still in the redacted text
    redacted_text = "Erik met [Person B]"
    redacted_words = [
        Word(text="Erik", start=0.0, end=1.0),
        Word(text="met", start=1.0, end=1.5),
        Word(text="[Person B]", start=1.5, end=2.0),
    ]

    with pytest.raises(AnonymizationViolation, match="raw name 'Erik' still present"):
        await save_anonymized_transcript(
            db=db,
            meeting_id="meeting-123",
            redacted_text=redacted_text,
            redacted_words=redacted_words,
            redaction_map=redaction_map,
            language="en",
            model_id="gliner",
        )


@pytest.mark.asyncio
async def test_save_anonymized_happy_path():
    """Properly redacted transcript is saved successfully."""
    db = FakeDatabase()
    redaction_map = {"Erik": "[Person A]", "Denis": "[Person B]"}
    redacted_text = "[Person A] met [Person B]"
    redacted_words = [
        Word(text="[Person A]", start=0.0, end=1.0),
        Word(text="met", start=1.0, end=1.5),
        Word(text="[Person B]", start=1.5, end=2.0),
    ]

    await save_anonymized_transcript(
        db=db,
        meeting_id="meeting-123",
        redacted_text=redacted_text,
        redacted_words=redacted_words,
        redaction_map=redaction_map,
        language="en",
        model_id="gliner",
    )

    # Verify it was saved
    assert len(db.saved_transcripts) == 1
    saved = db.saved_transcripts[0]
    assert saved["meeting_id"] == "meeting-123"
    assert saved["text"] == redacted_text
    assert saved["language"] == "en"
    assert saved["model_id"] == "gliner"


@pytest.mark.asyncio
async def test_save_anonymized_empty_redaction_map():
    """No redactions → no violation check needed."""
    db = FakeDatabase()
    redaction_map = {}
    redacted_text = "No names here"
    redacted_words = [
        Word(text="No", start=0.0, end=0.5),
        Word(text="names", start=0.5, end=1.0),
        Word(text="here", start=1.0, end=1.5),
    ]

    await save_anonymized_transcript(
        db=db,
        meeting_id="meeting-456",
        redacted_text=redacted_text,
        redacted_words=redacted_words,
        redaction_map=redaction_map,
        language="en",
        model_id="gliner",
    )

    assert len(db.saved_transcripts) == 1
