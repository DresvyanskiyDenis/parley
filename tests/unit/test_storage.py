from __future__ import annotations

import pytest

from stenopad.storage.db import Database


@pytest.mark.asyncio
async def test_schema_applies(tmp_db: Database) -> None:
    """Test that the schema applies successfully."""
    assert tmp_db.conn is not None


@pytest.mark.asyncio
async def test_create_meeting(tmp_db: Database) -> None:
    """Test creating a meeting."""
    await tmp_db.create_meeting("meeting-1", "Test Meeting")
    meeting = await tmp_db.get_meeting("meeting-1")
    assert meeting is not None
    assert meeting["title"] == "Test Meeting"


@pytest.mark.asyncio
async def test_create_transcript(tmp_db: Database) -> None:
    """Test creating a transcript."""
    await tmp_db.create_meeting("meeting-1", "Test Meeting")
    await tmp_db.create_transcript("transcript-1", "meeting-1", "Hello world test", language="en")
    transcript = await tmp_db.get_transcript("meeting-1")
    assert transcript is not None
    assert transcript["content"] == "Hello world test"


@pytest.mark.asyncio
async def test_create_summary(tmp_db: Database) -> None:
    """Test creating a summary."""
    await tmp_db.create_meeting("meeting-1", "Test Meeting")
    await tmp_db.create_template("template-1", "Test Template", "Summarize this.", is_builtin=True)
    await tmp_db.create_summary("summary-1", "meeting-1", "template-1", "This is a summary.")
    summaries = await tmp_db.list_summaries("meeting-1")
    assert len(summaries) == 1
    assert summaries[0]["content"] == "This is a summary."


@pytest.mark.asyncio
async def test_fts_search(tmp_db: Database) -> None:
    """Test FTS5 search functionality."""
    await tmp_db.create_meeting("meeting-1", "Test Meeting")
    await tmp_db.create_transcript("transcript-1", "meeting-1", "Hello world test", language="en")
    results = await tmp_db.search("world")
    assert len(results) > 0
    assert results[0]["meeting_id"] == "meeting-1"
    assert "world" in results[0]["snippet"].lower()
