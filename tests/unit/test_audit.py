from __future__ import annotations

import pytest

from stenopad.audit.logger import AuditLogger
from stenopad.storage.db import Database


@pytest.mark.asyncio
async def test_audit_log(tmp_db: Database) -> None:
    """Test audit logging."""
    await tmp_db.create_meeting("meeting-1", "Test Meeting")
    audit = AuditLogger(tmp_db)
    await audit.log("test_event", "meeting-1", {"key": "value"})

    assert tmp_db.conn is not None
    async with tmp_db.conn.execute(
        "SELECT * FROM audit_log WHERE event_type = ?", ("test_event",)
    ) as cursor:
        row = await cursor.fetchone()
        assert row is not None
        assert row["event_type"] == "test_event"
        assert row["meeting_id"] == "meeting-1"
        assert row["user"] is not None
