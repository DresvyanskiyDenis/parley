"""Unit tests for the anonymization pipeline."""

from __future__ import annotations

import pytest

from stenopad.models.messages import Word
from stenopad.ner import AnonymizationPipeline
from stenopad.ner.gliner import Entity, GLiNERDetector
from stenopad.ner.llm_ner import LLMVerifier


class FakeGLiNERDetector(GLiNERDetector):
    """Fake detector for deterministic testing."""

    def __init__(self, entities: list[Entity]) -> None:
        # Skip parent init — we don't need the real model
        self._entities = entities

    async def detect_pii(self, text: str) -> list[Entity]:
        """Return pre-configured entities (all labels — pipeline filters by label)."""
        return self._entities


class FakeLLMVerifier(LLMVerifier):
    """Fake LLM verifier for deterministic testing."""

    def __init__(self, missed_names: list[str]) -> None:
        # Skip parent init
        self._missed_names = missed_names

    async def find_missed_names(self, text: str, known_names: set[str]) -> list[str]:
        """Return pre-configured missed names."""
        return [n for n in self._missed_names if n not in known_names]


@pytest.mark.asyncio
async def test_pipeline_basic_two_names():
    """Two names detected by GLiNER → both appear in redaction_map."""
    detector = FakeGLiNERDetector(
        [
            Entity(text="Erik", start_char=0, end_char=4, label="person", score=0.95),
            Entity(text="Denis", start_char=10, end_char=15, label="person", score=0.92),
        ]
    )
    pipeline = AnonymizationPipeline(detector=detector)
    words = [
        Word(text="Erik", start=0.0, end=1.0, speaker=None),
        Word(text="and", start=1.0, end=1.5, speaker=None),
        Word(text="Denis", start=1.5, end=2.0, speaker=None),
        Word(text="met", start=2.0, end=2.5, speaker=None),
    ]

    result = await pipeline.anonymize(words)

    assert "Erik" in result.redaction_map
    assert "Denis" in result.redaction_map
    assert result.redaction_map["Erik"] == "[Person A]"
    assert result.redaction_map["Denis"] == "[Person B]"
    assert result.redacted_text == "[Person A] and [Person B] met"


@pytest.mark.asyncio
async def test_pipeline_speaker_binding():
    """Speakers from diarization are bound to [Person A], [Person B]."""
    detector = FakeGLiNERDetector(
        [
            Entity(text="Erik", start_char=0, end_char=4, label="person", score=0.95),
            Entity(text="Denis", start_char=10, end_char=15, label="person", score=0.92),
        ]
    )
    pipeline = AnonymizationPipeline(detector=detector)
    words = [
        Word(text="Erik", start=0.0, end=1.0, speaker="SPEAKER_00"),
        Word(text="Denis", start=1.5, end=2.0, speaker="SPEAKER_01"),
    ]
    speakers = [
        {"id": "SPEAKER_00", "label": "Erik"},
        {"id": "SPEAKER_01", "label": "Denis"},
    ]

    result = await pipeline.anonymize(words, speakers=speakers)

    # Speakers are bound first, in order
    assert result.redaction_map["Erik"] == "[Person A]"
    assert result.redaction_map["Denis"] == "[Person B]"


@pytest.mark.asyncio
async def test_pipeline_llm_adds_missed_name():
    """LLM verifier adds a missed name → it appears in the map after the speakers."""
    detector = FakeGLiNERDetector(
        [Entity(text="Erik", start_char=0, end_char=4, label="person", score=0.95)]
    )
    verifier = FakeLLMVerifier(missed_names=["Denis"])
    pipeline = AnonymizationPipeline(detector=detector, verifier=verifier)
    words = [
        Word(text="Erik", start=0.0, end=1.0, speaker=None),
        Word(text="and", start=1.0, end=1.5, speaker=None),
        Word(text="Denis", start=1.5, end=2.0, speaker=None),
    ]

    result = await pipeline.anonymize(words)

    assert "Erik" in result.redaction_map
    assert "Denis" in result.redaction_map
    assert result.redaction_map["Erik"] == "[Person A]"
    assert result.redaction_map["Denis"] == "[Person B]"
    assert result.redacted_text == "[Person A] and [Person B]"


@pytest.mark.asyncio
async def test_pipeline_idempotent():
    """Same inputs → same outputs."""
    detector = FakeGLiNERDetector(
        [
            Entity(text="Erik", start_char=0, end_char=4, label="person", score=0.95),
            Entity(text="Denis", start_char=10, end_char=15, label="person", score=0.92),
        ]
    )
    pipeline = AnonymizationPipeline(detector=detector)
    words = [
        Word(text="Erik", start=0.0, end=1.0, speaker=None),
        Word(text="Denis", start=1.5, end=2.0, speaker=None),
    ]

    result1 = await pipeline.anonymize(words)
    result2 = await pipeline.anonymize(words)

    assert result1.redaction_map == result2.redaction_map
    assert result1.redacted_text == result2.redacted_text


@pytest.mark.asyncio
async def test_pipeline_empty_text():
    """Empty transcript → empty result."""
    detector = FakeGLiNERDetector([])
    pipeline = AnonymizationPipeline(detector=detector)

    result = await pipeline.anonymize([])

    assert result.redacted_text == ""
    assert result.redaction_map == {}
    assert result.redacted_words == []


# --- Regression coverage for the adjacent-placeholder-collapse logic ---
# Inline loop at src/stenopad/ner/pipeline.py:97-119. Replaced the removed
# `_collapse_adjacent_dupes` helper after the multi-word redaction fix
# (problems.md #20, HANDOFF §5.11). Without these tests, a future refactor
# could re-break either the "collapse multi-word placeholder spans" or the
# "don't collapse plain repeated words" property and the suite would stay
# green.


@pytest.mark.asyncio
async def test_anonymize_collapses_consecutive_multi_word_person_placeholders():
    """Multi-word person "Alice Smith" → one [Person A] spanning both words.

    Token-level map expands "Alice Smith" → {"Alice": "[Person A]",
    "Smith": "[Person A]"} so each word gets the same placeholder; the
    consecutive-duplicate-placeholder loop then collapses them into one
    word that runs from Alice's start to Smith's end. The trailing
    non-placeholder word ("said") must survive untouched.
    """
    detector = FakeGLiNERDetector(
        [Entity(text="Alice Smith", start_char=0, end_char=11, label="person", score=0.95)]
    )
    pipeline = AnonymizationPipeline(detector=detector)
    words = [
        Word(text="Alice", start=0.0, end=0.4, speaker=None),
        Word(text="Smith", start=0.5, end=0.9, speaker=None),
        Word(text="said", start=1.0, end=1.3, speaker=None),
    ]

    result = await pipeline.anonymize(words)

    assert len(result.redacted_words) == 2
    assert result.redacted_words[0].text == "[Person A]"
    assert result.redacted_words[0].start == 0.0
    assert result.redacted_words[0].end == 0.9
    assert result.redacted_words[1].text == "said"
    assert result.redacted_words[1].start == 1.0
    assert result.redacted_words[1].end == 1.3
    assert result.redacted_text == "[Person A] said"


@pytest.mark.asyncio
async def test_anonymize_does_not_collapse_repeated_non_placeholder_words():
    """Plain repeated words ("yes yes") must NOT collapse.

    The loop only collapses tokens that look like placeholders
    (text.startswith("[") and text.endswith("]")). Two literal "yes"
    tokens have no brackets, so both survive.
    """
    detector = FakeGLiNERDetector([])
    pipeline = AnonymizationPipeline(detector=detector)
    words = [
        Word(text="yes", start=0.0, end=0.3, speaker=None),
        Word(text="yes", start=0.4, end=0.7, speaker=None),
    ]

    result = await pipeline.anonymize(words)

    assert len(result.redacted_words) == 2
    assert [w.text for w in result.redacted_words] == ["yes", "yes"]
    assert result.redacted_text == "yes yes"


@pytest.mark.asyncio
async def test_anonymize_collapses_three_token_placeholder_run():
    """Three-token entity "Mr. Bob Jones" → one [Person A] spanning all three.

    Verifies the loop extends the kept placeholder's end across an
    arbitrary number of consecutive duplicates (not just two).
    """
    detector = FakeGLiNERDetector(
        [Entity(text="Mr. Bob Jones", start_char=0, end_char=13, label="person", score=0.95)]
    )
    pipeline = AnonymizationPipeline(detector=detector)
    words = [
        Word(text="Mr.", start=0.0, end=0.3, speaker=None),
        Word(text="Bob", start=0.4, end=0.7, speaker=None),
        Word(text="Jones", start=0.8, end=1.1, speaker=None),
    ]

    result = await pipeline.anonymize(words)

    assert len(result.redacted_words) == 1
    assert result.redacted_words[0].text == "[Person A]"
    assert result.redacted_words[0].start == 0.0
    assert result.redacted_words[0].end == 1.1
    assert result.redacted_text == "[Person A]"
