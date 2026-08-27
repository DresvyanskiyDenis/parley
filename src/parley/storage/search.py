from __future__ import annotations

from dataclasses import dataclass

SEARCH_SQL = """
SELECT meeting_id, 'transcript' AS type, snippet(transcripts_fts, 0, '<mark>', '</mark>', '…', 16) AS snippet, rank
FROM transcripts_fts
WHERE transcripts_fts MATCH ?
UNION ALL
SELECT meeting_id, 'summary' AS type, snippet(summaries_fts, 0, '<mark>', '</mark>', '…', 16) AS snippet, rank
FROM summaries_fts
WHERE summaries_fts MATCH ?
ORDER BY rank LIMIT ?
"""


@dataclass(frozen=True)
class Hit:
    meeting_id: str
    type: str
    snippet: str
    rank: float
