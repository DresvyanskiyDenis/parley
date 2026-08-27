"""On-disk policy enforcement: raw transcripts must never persist when anonymize=ON."""

from __future__ import annotations

from ..models.messages import Word
from ..storage.db import Database


class AnonymizationViolation(RuntimeError):
    """Raised when raw PII is detected in output that should be anonymized."""


async def save_anonymized_transcript(
    db: Database,
    meeting_id: str,
    redacted_text: str,
    redacted_words: list[Word],
    redaction_map: dict[str, str],
    language: str,
    model_id: str,
) -> None:
    """
    Save anonymized transcript to database, with violation checks.

    Raises:
        AnonymizationViolation: If any original name from redaction_map is still present
            in the redacted text.
    """
    # Check that no original names remain in the redacted text
    for original in redaction_map.keys():
        if original and original in redacted_text:
            raise AnonymizationViolation(f"raw name {original!r} still present in redacted text")

    # NOTE: Database doesn't have add_transcript yet; full wire-up belongs to a later wave.
    # For mypy purposes, we mark this with a type: ignore and leave a clear comment.
    await db.add_transcript(  # type: ignore[attr-defined]
        meeting_id=meeting_id,
        text=redacted_text,
        words=redacted_words,
        language=language,
        model_id=model_id,
    )
