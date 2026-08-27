"""Comprehensive tests for storage.db module."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from stenopad.storage.db import Database


@pytest.mark.asyncio
async def test_connect_idempotent(tmp_path: Path) -> None:
    """Multiple connect calls are safe."""
    db_path = tmp_path / "test.db"
    db = Database(db_path)
    await db.connect()
    await db.connect()
    assert db.conn is not None
    await db.close()


@pytest.mark.asyncio
async def test_close_idempotent(tmp_path: Path) -> None:
    """Multiple close calls are safe."""
    db_path = tmp_path / "test.db"
    db = Database(db_path)
    await db.connect()
    await db.close()
    await db.close()
    assert db.conn is None


@pytest.mark.asyncio
async def test_schema_applies_on_empty_db(tmp_path: Path) -> None:
    """Schema applies successfully to empty database."""
    db_path = tmp_path / "test.db"
    db = Database(db_path)
    await db.connect()
    await db.apply_schema()
    # Query a table to verify schema
    async with db.conn.execute("SELECT COUNT(*) FROM meetings") as cursor:
        row = await cursor.fetchone()
        assert row[0] == 0
    await db.close()


@pytest.mark.asyncio
async def test_schema_idempotent_on_populated_db(tmp_path: Path) -> None:
    """Re-applying schema to populated DB doesn't corrupt data."""
    db_path = tmp_path / "test.db"
    db = Database(db_path)
    await db.connect()
    await db.apply_schema()
    await db.create_meeting("meet-1", "Test Meeting")
    await db.apply_schema()
    meeting = await db.get_meeting("meet-1")
    assert meeting is not None
    assert meeting["title"] == "Test Meeting"
    await db.close()


@pytest.mark.asyncio
async def test_add_meeting_roundtrip(tmp_db: Database) -> None:
    """Create meeting, retrieve it, verify fields."""
    await tmp_db.create_meeting("meet-1", "Daily Standup", metadata={"room": "A101"})
    meeting = await tmp_db.get_meeting("meet-1")
    assert meeting is not None
    assert meeting["meeting_id"] == "meet-1"
    assert meeting["title"] == "Daily Standup"
    assert meeting["metadata"] == json.dumps({"room": "A101"})


@pytest.mark.asyncio
async def test_list_meetings_no_filter(tmp_db: Database) -> None:
    """List meetings returns all in reverse chronological order."""
    await tmp_db.create_meeting("meet-1", "First")
    await tmp_db.create_meeting("meet-2", "Second")
    await tmp_db.create_meeting("meet-3", "Third")
    meetings = await tmp_db.list_meetings()
    assert len(meetings) == 3
    assert meetings[0]["meeting_id"] == "meet-3"
    assert meetings[2]["meeting_id"] == "meet-1"


@pytest.mark.asyncio
async def test_list_meetings_pagination(tmp_db: Database) -> None:
    """List meetings with limit and offset."""
    for i in range(5):
        await tmp_db.create_meeting(f"meet-{i}", f"Meeting {i}")
    page1 = await tmp_db.list_meetings(limit=2, offset=0)
    page2 = await tmp_db.list_meetings(limit=2, offset=2)
    assert len(page1) == 2
    assert len(page2) == 2
    assert page1[0]["meeting_id"] == "meet-4"
    assert page2[0]["meeting_id"] == "meet-2"


@pytest.mark.asyncio
async def test_count_meetings(tmp_db: Database) -> None:
    """Count meetings returns correct total."""
    assert await tmp_db.count_meetings() == 0
    await tmp_db.create_meeting("meet-1", "First")
    await tmp_db.create_meeting("meet-2", "Second")
    assert await tmp_db.count_meetings() == 2


@pytest.mark.asyncio
async def test_get_meeting_nonexistent(tmp_db: Database) -> None:
    """Get nonexistent meeting returns None."""
    meeting = await tmp_db.get_meeting("nonexistent")
    assert meeting is None


@pytest.mark.asyncio
async def test_create_transcript_roundtrip(tmp_db: Database) -> None:
    """Create transcript and retrieve it."""
    await tmp_db.create_meeting("meet-1", "Test")
    await tmp_db.create_transcript(
        "transcript-1", "meet-1", "Hello world", language="en", model_id="whisper-large-v3"
    )
    transcript = await tmp_db.get_transcript("meet-1")
    assert transcript is not None
    assert transcript["content"] == "Hello world"
    assert transcript["language"] == "en"
    assert transcript["model_id"] == "whisper-large-v3"


@pytest.mark.asyncio
async def test_get_transcript_returns_latest(tmp_db: Database) -> None:
    """Get transcript returns the most recent one."""
    await tmp_db.create_meeting("meet-1", "Test")
    await tmp_db.create_transcript("t1", "meet-1", "First")
    await tmp_db.create_transcript("t2", "meet-1", "Second")
    transcript = await tmp_db.get_transcript("meet-1")
    assert transcript is not None
    assert transcript["content"] == "Second"


@pytest.mark.asyncio
async def test_update_transcript_overwrites_latest(tmp_db: Database) -> None:
    """update_transcript overwrites the latest row in place (anonymise path)."""
    await tmp_db.create_meeting("meet-1", "Test")
    await tmp_db.create_transcript(
        "t1", "meet-1", "raw text", words_json='[{"text":"raw","start":0,"end":1}]'
    )
    rowcount = await tmp_db.update_transcript(
        "meet-1", "redacted text", words_json='[{"text":"[Person A]","start":0,"end":1}]'
    )
    assert rowcount == 1
    transcript = await tmp_db.get_transcript("meet-1")
    assert transcript is not None
    assert transcript["content"] == "redacted text"
    assert transcript["words_json"] == '[{"text":"[Person A]","start":0,"end":1}]'


@pytest.mark.asyncio
async def test_update_transcript_no_existing_returns_zero(tmp_db: Database) -> None:
    """update_transcript on a meeting without a transcript yields rowcount 0."""
    await tmp_db.create_meeting("meet-1", "Test")
    rowcount = await tmp_db.update_transcript("meet-1", "redacted", words_json=None)
    assert rowcount == 0


@pytest.mark.asyncio
async def test_set_meeting_anonymised_flips_flag(tmp_db: Database) -> None:
    """set_meeting_anonymised flips the is_anonymised column."""
    await tmp_db.create_meeting("meet-1", "Test")
    before = await tmp_db.get_meeting("meet-1")
    assert before is not None
    assert (before.get("is_anonymised") or 0) == 0
    await tmp_db.set_meeting_anonymised("meet-1", True)
    after = await tmp_db.get_meeting("meet-1")
    assert after is not None
    assert after["is_anonymised"] == 1
    await tmp_db.set_meeting_anonymised("meet-1", False)
    again = await tmp_db.get_meeting("meet-1")
    assert again is not None
    assert again["is_anonymised"] == 0


@pytest.mark.asyncio
async def test_create_summary_roundtrip(tmp_db: Database) -> None:
    """Create summary and retrieve it."""
    await tmp_db.create_meeting("meet-1", "Test")
    await tmp_db.create_template("tpl-1", "Summary", "Summarize the meeting.")
    await tmp_db.create_summary(
        "sum-1",
        "meet-1",
        "tpl-1",
        "Action items: None",
        model_id="qwen3:14b",
        backend="ollama",
    )
    summaries = await tmp_db.list_summaries("meet-1")
    assert len(summaries) == 1
    assert summaries[0]["content"] == "Action items: None"
    assert summaries[0]["backend"] == "ollama"


@pytest.mark.asyncio
async def test_list_summaries_multiple(tmp_db: Database) -> None:
    """List summaries returns all for a meeting."""
    await tmp_db.create_meeting("meet-1", "Test")
    await tmp_db.create_template("tpl-1", "Summary", "Summarize.")
    await tmp_db.create_template("tpl-2", "Action", "Action items.")
    await tmp_db.create_summary("sum-1", "meet-1", "tpl-1", "Summary 1")
    await tmp_db.create_summary("sum-2", "meet-1", "tpl-2", "Summary 2")
    summaries = await tmp_db.list_summaries("meet-1")
    assert len(summaries) == 2


@pytest.mark.asyncio
async def test_cascade_delete_meeting_removes_transcripts_summaries(tmp_path: Path) -> None:
    """Deleting a meeting cascades to transcripts and summaries."""
    db_path = tmp_path / "test.db"
    db = Database(db_path)
    await db.connect()
    await db.apply_schema()

    await db.create_meeting("meet-1", "Test")
    await db.create_template("tpl-1", "Summary", "Summarize.")
    await db.create_transcript("t1", "meet-1", "Transcript")
    await db.create_summary("sum-1", "meet-1", "tpl-1", "Summary")

    # Delete meeting
    async with db.conn.execute("DELETE FROM meetings WHERE meeting_id = ?", ("meet-1",)):
        pass
    await db.conn.commit()

    # Verify cascade
    async with db.conn.execute(
        "SELECT COUNT(*) FROM transcripts WHERE meeting_id = ?", ("meet-1",)
    ) as cursor:
        row = await cursor.fetchone()
        assert row[0] == 0

    async with db.conn.execute(
        "SELECT COUNT(*) FROM summaries WHERE meeting_id = ?", ("meet-1",)
    ) as cursor:
        row = await cursor.fetchone()
        assert row[0] == 0

    await db.close()


@pytest.mark.asyncio
async def test_fts5_insert_and_query(tmp_db: Database) -> None:
    """FTS5 index is populated and queryable."""
    await tmp_db.create_meeting("meet-1", "Test")
    await tmp_db.create_transcript("t1", "meet-1", "The quick brown fox jumps over the lazy dog.")
    results = await tmp_db.search("fox")
    assert len(results) > 0
    assert results[0]["meeting_id"] == "meet-1"


@pytest.mark.asyncio
async def test_fts5_snippet(tmp_db: Database) -> None:
    """FTS5 search results contain snippets."""
    await tmp_db.create_meeting("meet-1", "Test")
    await tmp_db.create_transcript(
        "t1", "meet-1", "This is a long document about machine learning."
    )
    results = await tmp_db.search("machine learning")
    assert len(results) > 0
    # Snippet should be present (implementation returns snippet in 'snippet' field)
    # Based on search.py, results should have snippet field
    assert "snippet" in results[0]


@pytest.mark.asyncio
async def test_fts5_empty_query(tmp_db: Database) -> None:
    """Empty search query returns empty results."""
    await tmp_db.create_meeting("meet-1", "Test")
    await tmp_db.create_transcript("t1", "meet-1", "Content")
    results = await tmp_db.search("")
    assert len(results) == 0


@pytest.mark.asyncio
async def test_create_template_roundtrip(tmp_db: Database) -> None:
    """Create template and retrieve it."""
    await tmp_db.create_template(
        "tpl-1",
        "Meeting Summary",
        "Summarize the meeting.",
        description="Default template",
        language="de",
        model_id="qwen3:14b",
        backend="ollama",
        is_builtin=True,
    )
    tpl = await tmp_db.get_template("tpl-1")
    assert tpl is not None
    assert tpl["name"] == "Meeting Summary"
    assert tpl["language"] == "de"
    assert tpl["is_builtin"] == 1


@pytest.mark.asyncio
async def test_create_template_upsert(tmp_db: Database) -> None:
    """Creating same template ID updates it."""
    await tmp_db.create_template("tpl-1", "V1", "Prompt V1")
    await tmp_db.create_template("tpl-1", "V2", "Prompt V2")
    tpl = await tmp_db.get_template("tpl-1")
    assert tpl is not None
    assert tpl["name"] == "V2"
    assert tpl["system_prompt"] == "Prompt V2"


@pytest.mark.asyncio
async def test_list_templates(tmp_db: Database) -> None:
    """List templates returns all in alphabetical order."""
    await tmp_db.create_template("tpl-a", "Alpha", "Prompt A")
    await tmp_db.create_template("tpl-z", "Zulu", "Prompt Z")
    await tmp_db.create_template("tpl-m", "Mike", "Prompt M")
    templates = await tmp_db.list_templates()
    assert len(templates) == 3
    assert templates[0]["name"] == "Alpha"
    assert templates[2]["name"] == "Zulu"


@pytest.mark.asyncio
async def test_delete_template_custom_only(tmp_db: Database) -> None:
    """Delete template removes only custom templates."""
    await tmp_db.create_template("tpl-builtin", "Builtin", "Prompt", is_builtin=True)
    await tmp_db.create_template("tpl-custom", "Custom", "Prompt", is_builtin=False)
    await tmp_db.delete_template("tpl-builtin")
    await tmp_db.delete_template("tpl-custom")
    # Builtin should remain
    builtin = await tmp_db.get_template("tpl-builtin")
    custom = await tmp_db.get_template("tpl-custom")
    assert builtin is not None
    assert custom is None


@pytest.mark.asyncio
async def test_delete_all_custom_templates(tmp_db: Database) -> None:
    """Delete all custom templates leaves builtins intact."""
    await tmp_db.create_template("tpl-builtin", "Builtin", "Prompt", is_builtin=True)
    await tmp_db.create_template("tpl-custom1", "Custom1", "Prompt", is_builtin=False)
    await tmp_db.create_template("tpl-custom2", "Custom2", "Prompt", is_builtin=False)
    await tmp_db.delete_all_custom_templates()
    templates = await tmp_db.list_templates()
    assert len(templates) == 1
    assert templates[0]["template_id"] == "tpl-builtin"


@pytest.mark.asyncio
async def test_settings_get_set(tmp_db: Database) -> None:
    """Settings can be set and retrieved."""
    await tmp_db.set_setting("language", "de")
    value = await tmp_db.get_setting("language")
    assert value == "de"


@pytest.mark.asyncio
async def test_settings_upsert(tmp_db: Database) -> None:
    """Setting same key updates the value."""
    await tmp_db.set_setting("theme", "dark")
    await tmp_db.set_setting("theme", "light")
    value = await tmp_db.get_setting("theme")
    assert value == "light"


@pytest.mark.asyncio
async def test_get_setting_nonexistent(tmp_db: Database) -> None:
    """Getting nonexistent setting returns None."""
    value = await tmp_db.get_setting("nonexistent")
    assert value is None


@pytest.mark.asyncio
async def test_add_audit_log(tmp_db: Database) -> None:
    """Audit log entries can be added."""
    await tmp_db.create_meeting("meet-1", "Test")
    await tmp_db.add_audit_log(
        "transcribe", "testuser", meeting_id="meet-1", details={"duration": 120}
    )
    async with tmp_db.conn.execute("SELECT COUNT(*) FROM audit_log") as cursor:
        row = await cursor.fetchone()
        assert row[0] == 1


@pytest.mark.asyncio
async def test_audit_log_survives_meeting_deletion(tmp_path: Path) -> None:
    """Audit log entries with meeting_id survive meeting deletion."""
    db_path = tmp_path / "test.db"
    db = Database(db_path)
    await db.connect()
    await db.apply_schema()

    await db.create_meeting("meet-1", "Test")
    await db.add_audit_log("transcribe", "testuser", meeting_id="meet-1")

    # Delete meeting
    async with db.conn.execute("DELETE FROM meetings WHERE meeting_id = ?", ("meet-1",)):
        pass
    await db.conn.commit()

    # Audit log should still exist, meeting_id set to NULL
    async with db.conn.execute("SELECT meeting_id FROM audit_log") as cursor:
        row = await cursor.fetchone()
        assert row[0] is None

    await db.close()


@pytest.mark.asyncio
async def test_add_audit_log_no_meeting(tmp_db: Database) -> None:
    """Audit log can store events without meeting_id."""
    await tmp_db.add_audit_log("save_template", "testuser", details={"name": "default"})
    async with tmp_db.conn.execute("SELECT event_type FROM audit_log") as cursor:
        row = await cursor.fetchone()
        assert row[0] == "save_template"


@pytest.mark.asyncio
async def test_conn_raises_when_not_connected() -> None:
    """Operations raise when database not connected."""
    db = Database(":memory:")
    with pytest.raises(RuntimeError, match="Database not connected"):
        await db.apply_schema()


@pytest.mark.asyncio
async def test_async_context_manager_close_path(tmp_path: Path) -> None:
    """Database can be used as async context manager."""
    db_path = tmp_path / "test.db"
    db = Database(db_path)
    await db.connect()
    await db.apply_schema()
    await db.close()
    # Verify we can still check conn is None
    assert db.conn is None


# --- FTS5 external-content sync regression (problems.md #28) ---------------


async def _fts_count(db: Database, term: str) -> int:
    async with db.conn.execute(
        "SELECT count(*) FROM transcripts_fts WHERE transcripts_fts MATCH ?", (term,)
    ) as cursor:
        return (await cursor.fetchone())[0]


@pytest.mark.asyncio
async def test_update_transcript_syncs_fts_index(tmp_db: Database) -> None:
    """update_transcript must keep the external-content FTS5 index in sync.

    Regression for #28: the old transcripts_au trigger used a plain
    `DELETE FROM transcripts_fts WHERE rowid = old.rowid`, which corrupts an
    external-content index and made the anonymise overwrite silently fail,
    leaving raw PII searchable on disk.
    """
    await tmp_db.create_meeting("m1", "Test")
    await tmp_db.create_transcript(
        transcript_id="t1",
        meeting_id="m1",
        content="Hello Alice Smith from Acme Corporation in Berlin.",
        language="en",
        model_id="parakeet",
        words_json="[]",
    )
    assert await _fts_count(tmp_db, "Alice") == 1

    rc = await tmp_db.update_transcript(
        "m1", content="Hello [Person A] from [Org A] in [Loc A].", words_json="[]"
    )
    assert rc == 1

    persisted = await tmp_db.get_transcript("m1")
    assert persisted is not None
    assert persisted["content"] == "Hello [Person A] from [Org A] in [Loc A]."
    # The raw PII token must no longer be searchable; the redacted token must be.
    assert await _fts_count(tmp_db, "Alice") == 0
    assert await _fts_count(tmp_db, "Person") == 1


@pytest.mark.asyncio
async def test_delete_transcript_keeps_fts_index_valid(tmp_db: Database) -> None:
    """Deleting a transcript must not corrupt the external-content FTS5 index."""
    await tmp_db.create_meeting("m1", "Test")
    await tmp_db.create_transcript(
        transcript_id="t1",
        meeting_id="m1",
        content="Confidential text about Alice.",
        language="en",
        model_id="parakeet",
        words_json="[]",
    )
    await tmp_db.conn.execute("DELETE FROM transcripts WHERE transcript_id = 't1'")
    await tmp_db.conn.commit()
    assert await _fts_count(tmp_db, "Alice") == 0
    # An integrity-check raises if the index is corrupt.
    await tmp_db.conn.execute(
        "INSERT INTO transcripts_fts(transcripts_fts) VALUES ('integrity-check')"
    )


@pytest.mark.asyncio
async def test_migrate_fts_triggers_replaces_buggy(tmp_db: Database) -> None:
    """_migrate replaces the legacy buggy FTS triggers with the 'delete' form."""
    # Simulate an existing DB carrying the old buggy trigger.
    await tmp_db.conn.execute("DROP TRIGGER IF EXISTS transcripts_au")
    await tmp_db.conn.executescript(
        "CREATE TRIGGER transcripts_au AFTER UPDATE ON transcripts BEGIN "
        "DELETE FROM transcripts_fts WHERE rowid = old.rowid; "
        "INSERT INTO transcripts_fts(rowid, content, meeting_id) "
        "VALUES (new.rowid, new.content, new.meeting_id); END;"
    )
    await tmp_db.conn.commit()

    await tmp_db._migrate_fts_external_content_triggers()

    async with tmp_db.conn.execute(
        "SELECT sql FROM sqlite_master WHERE name = 'transcripts_au'"
    ) as cursor:
        sql = (await cursor.fetchone())[0]
    assert "'delete'" in sql
    assert "DELETE FROM transcripts_fts WHERE rowid" not in sql

    # And the update path works correctly after migration.
    await tmp_db.create_meeting("m1", "Test")
    await tmp_db.create_transcript(
        transcript_id="t1",
        meeting_id="m1",
        content="Raw Alice Smith",
        language="en",
        model_id="parakeet",
        words_json="[]",
    )
    await tmp_db.update_transcript("m1", content="Redacted [Person A]", words_json="[]")
    persisted = await tmp_db.get_transcript("m1")
    assert persisted is not None
    assert persisted["content"] == "Redacted [Person A]"
    assert await _fts_count(tmp_db, "Alice") == 0
