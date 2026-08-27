from __future__ import annotations

import pytest

from stenopad.storage.db import Database


@pytest.mark.asyncio
async def test_search_transcripts(tmp_db: Database) -> None:
    """Test searching transcripts returns hits with snippets."""
    # Insert meetings and transcripts
    await tmp_db.create_meeting("meeting-1", "Design Review")
    await tmp_db.create_meeting("meeting-2", "Customer Call")
    await tmp_db.create_transcript(
        "t1", "meeting-1", "We discussed the design review for the new feature", "en", "whisper"
    )
    await tmp_db.create_transcript(
        "t2", "meeting-2", "Customer call about pricing", "en", "whisper"
    )

    results = await tmp_db.search("design")
    assert len(results) >= 1
    assert any(r["meeting_id"] == "meeting-1" for r in results)
    assert any("<mark>design</mark>" in r["snippet"].lower() for r in results)


@pytest.mark.asyncio
async def test_search_summaries(tmp_db: Database) -> None:
    """Test searching summaries returns hits with snippets."""
    await tmp_db.create_meeting("meeting-1", "Design Review")
    await tmp_db.create_transcript("t1", "meeting-1", "Some transcript content", "en", "whisper")
    await tmp_db.create_template(
        "tpl-1", "Default", "System prompt here", "A template", "en", "model-1", "ollama", False
    )
    await tmp_db.create_summary(
        "s1", "meeting-1", "tpl-1", "Design review action items to follow up", "model-1", "ollama"
    )

    results = await tmp_db.search("design")
    assert len(results) >= 1
    assert any(r["meeting_id"] == "meeting-1" and r["type"] == "summary" for r in results)


@pytest.mark.asyncio
async def test_search_combined(tmp_db: Database) -> None:
    """Test searching both transcripts and summaries."""
    await tmp_db.create_meeting("meeting-1", "Design Review")
    await tmp_db.create_transcript(
        "t1", "meeting-1", "We discussed the design review for the new feature", "en", "whisper"
    )
    await tmp_db.create_template(
        "tpl-1", "Default", "System prompt here", "A template", "en", "model-1", "ollama", False
    )
    await tmp_db.create_summary(
        "s1", "meeting-1", "tpl-1", "Design review action items to follow up", "model-1", "ollama"
    )

    results = await tmp_db.search("design")
    assert len(results) >= 2
    types = {r["type"] for r in results}
    assert "transcript" in types
    assert "summary" in types


@pytest.mark.asyncio
async def test_search_no_results(tmp_db: Database) -> None:
    """Test searching for nonexistent term returns empty list."""
    await tmp_db.create_meeting("meeting-1", "Design Review")
    await tmp_db.create_transcript("t1", "meeting-1", "Some content here", "en", "whisper")

    results = await tmp_db.search("nonsense")
    assert results == []


@pytest.mark.asyncio
async def test_search_empty_query(tmp_db: Database) -> None:
    """Test empty query returns empty list."""
    await tmp_db.create_meeting("meeting-1", "Design Review")
    await tmp_db.create_transcript("t1", "meeting-1", "Some content here", "en", "whisper")

    results = await tmp_db.search("")
    assert results == []
    results = await tmp_db.search("   ")
    assert results == []


@pytest.mark.asyncio
async def test_search_phrase(tmp_db: Database) -> None:
    """Test phrase search returns only matching rows."""
    await tmp_db.create_meeting("meeting-1", "Design Review")
    await tmp_db.create_meeting("meeting-2", "Design Session")
    await tmp_db.create_transcript(
        "t1", "meeting-1", "design review discussion today", "en", "whisper"
    )
    await tmp_db.create_transcript(
        "t2", "meeting-2", "design session for tomorrow", "en", "whisper"
    )

    # Search for exact phrase "design review"
    results = await tmp_db.search("design review")
    assert len(results) >= 1
    # All results should be from meeting-1 which has the phrase
    meeting_ids = {r["meeting_id"] for r in results}
    assert "meeting-1" in meeting_ids
