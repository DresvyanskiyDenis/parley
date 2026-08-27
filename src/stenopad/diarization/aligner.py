from __future__ import annotations
from collections.abc import Iterable

from ..models.messages import DiarSegment, Word


def align_words_to_segments(words: Iterable[Word], segments: Iterable[DiarSegment]) -> list[Word]:
    """Assign each word to the diarization segment with the longest temporal overlap.

    Returns a new list of Word objects with `.speaker` populated when an overlapping segment exists.
    Words with no overlap (silence, music) retain speaker=None.
    """
    seg_list = list(segments)
    out: list[Word] = []
    for w in words:
        best: DiarSegment | None = None
        best_overlap = 0.0
        for s in seg_list:
            overlap = max(0.0, min(w.end, s.end) - max(w.start, s.start))
            if overlap > best_overlap:
                best_overlap = overlap
                best = s
        out.append(
            Word(
                text=w.text,
                start=w.start,
                end=w.end,
                speaker=best.speaker_id if best else None,
            )
        )
    return out
