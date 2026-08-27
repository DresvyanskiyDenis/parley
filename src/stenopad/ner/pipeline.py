"""Two-pass anonymization pipeline: GLiNER + LLM verification."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from ..models.messages import Word
from .gliner import Entity, GLiNERDetector
from .llm_ner import LLMVerifier


@dataclass
class AnonymizationResult:
    """Result of the anonymization pipeline."""

    redacted_text: str
    redacted_words: list[Word]
    # original entity (full string) → placeholder, e.g. "Alice Smith" → "[Person A]"
    redaction_map: dict[str, str] = field(default_factory=dict)


class AnonymizationPipeline:
    """Orchestrates two-pass NER: deterministic GLiNER + optional LLM verifier.

    Redaction strategy: the detector returns entity spans (potentially
    multi-word, e.g. "Alice Smith", "Acme Corporation"). For each entity we
    derive a token-level map so that the per-word redaction loop matches
    every constituent token. The joined `redacted_text` is computed from the
    redacted words, with consecutive identical placeholders collapsed so
    multi-word names render as "[Person A]" once instead of "[Person A]
    [Person A]".
    """

    # Maps GLiNER label → human-readable category used in placeholders.
    # Anything outside this set falls back to "Entity".
    _LABEL_TO_CATEGORY: dict[str, str] = {
        "person": "Person",
        "organization": "Organization",
        "location": "Location",
    }

    def __init__(self, detector: GLiNERDetector, verifier: LLMVerifier | None = None) -> None:
        self._detector = detector
        self._verifier = verifier

    async def anonymize(
        self,
        words: Iterable[Word],
        speakers: list[dict[str, str]] | None = None,
    ) -> AnonymizationResult:
        """
        Anonymize a transcript.

        Args:
            words: Transcript words with timing and speaker info
            speakers: Diarization speaker metadata, e.g. [{"id": "SPEAKER_00", "label": "Erik"}, ...]

        Returns:
            AnonymizationResult with redacted text, words, and the redaction map
        """
        word_list = list(words)
        text = " ".join(w.text for w in word_list)

        # Pass 1: GLiNER detection (now includes organization + location).
        entities = await self._detector.detect_pii(text)

        # Pass 2: LLM verification (optional — names only, hardest to detect deterministically).
        person_entities = [e for e in entities if e.label == "person"]
        if self._verifier is not None:
            seed_names = {e.text for e in person_entities}
            extra_names = await self._verifier.find_missed_names(text, seed_names)
            for name in extra_names:
                # The verifier returns bare strings; treat as persons. Synthetic
                # spans (0,0) — we only use entity.text for the redaction map.
                if name and name not in seed_names:
                    entities.append(Entity(text=name, start_char=0, end_char=0, label="person"))
                    seed_names.add(name)

        redaction_map = self._build_map(entities, speakers)
        # Token-level map so single-word lookups can hit multi-word entities.
        # ("Alice Smith" → "[Person A]" expands to {"Alice": "[Person A]", "Smith": "[Person A]"}.)
        token_map = self._expand_token_map(redaction_map)

        # Apply redaction to words. The token map is keyed case-sensitively to
        # match transcript casing; if the model returns a different case than
        # the transcript word, the entry won't match — accepted for v1.
        per_word = [
            Word(
                text=token_map.get(_strip_punct(w.text), w.text),
                start=w.start,
                end=w.end,
                speaker=w.speaker,
            )
            for w in word_list
        ]
        # Drop consecutive duplicate-placeholder words so multi-word entities
        # render once. We keep the FIRST occurrence (preserving its start
        # timestamp for audio-seek) and discard the rest; the dropped tokens'
        # audio range falls implicitly under the kept placeholder. Only
        # placeholder-looking tokens are collapsed — ordinary repeated words
        # ("yes yes") survive.
        redacted_words: list[Word] = []
        last_placeholder: str | None = None
        for w in per_word:
            is_placeholder = w.text.startswith("[") and w.text.endswith("]")
            if is_placeholder and w.text == last_placeholder:
                # Extend the previous kept placeholder's end timestamp so it
                # covers the full multi-word span.
                if redacted_words:
                    redacted_words[-1] = Word(
                        text=redacted_words[-1].text,
                        start=redacted_words[-1].start,
                        end=w.end,
                        speaker=redacted_words[-1].speaker,
                    )
                continue
            redacted_words.append(w)
            last_placeholder = w.text if is_placeholder else None
        redacted_text = " ".join(w.text for w in redacted_words)
        return AnonymizationResult(
            redacted_text=redacted_text,
            redacted_words=redacted_words,
            redaction_map=redaction_map,
        )

    def _build_map(
        self,
        entities: list[Entity],
        speakers: list[dict[str, str]] | None,
    ) -> dict[str, str]:
        """
        Build entity-level redaction map.

        Speakers bind first as Persons; remaining entities get category-scoped
        sequential placeholders ([Person A], [Organization A], [Location A]).
        """
        out: dict[str, str] = {}
        counters: dict[str, int] = {}

        def _next_placeholder(category: str) -> str:
            idx = counters.get(category, 0)
            counters[category] = idx + 1
            return f"[{category} {chr(ord('A') + idx)}]"

        if speakers:
            for sp in speakers:
                label = sp.get("label") or sp.get("id")
                if label and label not in out:
                    out[label] = _next_placeholder("Person")

        for ent in entities:
            name = ent.text.strip()
            if not name or name in out:
                continue
            category = self._LABEL_TO_CATEGORY.get(ent.label, "Entity")
            out[name] = _next_placeholder(category)
        return out

    @staticmethod
    def _expand_token_map(entity_map: dict[str, str]) -> dict[str, str]:
        """Expand a multi-word-entity map to a single-token lookup map.

        "Alice Smith" → "[Person A]" expands to two entries
        ("Alice", "Smith") both pointing at "[Person A]".
        Single-token entities pass through unchanged.

        Last write wins if two entities share a token (e.g. "John Smith"
        and "Jane Smith" both contain "Smith") — acceptable for v1; the
        ambiguity is inherent and surfacing it would require span-level
        replacement instead of token-level.
        """
        out: dict[str, str] = {}
        for entity_text, placeholder in entity_map.items():
            for token in entity_text.split():
                stripped = _strip_punct(token)
                if stripped:
                    out[stripped] = placeholder
        return out


def _strip_punct(token: str) -> str:
    """Strip leading/trailing punctuation so "Smith." matches "Smith"."""
    return token.strip(".,;:!?\"'()[]{}")
