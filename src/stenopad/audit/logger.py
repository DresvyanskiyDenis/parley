from __future__ import annotations

import getpass
import json
import os
from typing import Any

from stenopad.storage.db import Database


def _decode_details(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8", errors="replace")
    if isinstance(raw, str) and raw:
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            return {}
        if isinstance(value, dict):
            return value
    return {}


class AuditLogger:
    """Audit logger for tracking events."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self._user: str | None = None

    def _get_user(self) -> str:
        """Get the current user name."""
        if self._user is None:
            try:
                self._user = os.getlogin()
            except OSError:
                self._user = getpass.getuser()
        return self._user

    async def log(
        self, event_type: str, meeting_id: str | None = None, details: dict[str, Any] | None = None
    ) -> None:
        """Log an audit event."""
        user = self._get_user()
        await self.db.add_audit_log(event_type, user, meeting_id, details)

    async def query(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        event_types: list[str] | None = None,
        meeting_id: str | None = None,
        since_iso: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """Return audit entries in reverse-chronological order with total count."""
        assert self.db.conn is not None, "Database connection not initialized"

        conditions = []
        params: list[Any] = []

        if event_types:
            placeholders = ",".join("?" * len(event_types))
            conditions.append(f"event_type IN ({placeholders})")
            params.extend(event_types)

        if meeting_id:
            conditions.append("meeting_id = ?")
            params.append(meeting_id)

        if since_iso:
            conditions.append("timestamp >= ?")
            params.append(since_iso)

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        # Count total matching rows
        count_query = f"SELECT COUNT(*) FROM audit_log {where_clause}"
        cursor = await self.db.conn.execute(count_query, params)
        row = await cursor.fetchone()
        total = row[0] if row else 0

        # Fetch paginated results
        query_sql = f"""
            SELECT id, timestamp, event_type, meeting_id, user, details
            FROM audit_log
            {where_clause}
            ORDER BY timestamp DESC
            LIMIT ? OFFSET ?
        """
        params.extend([limit, offset])

        cursor = await self.db.conn.execute(query_sql, params)
        rows = await cursor.fetchall()

        entries = [
            {
                "id": row[0],
                "timestamp": row[1],
                "event_type": row[2],
                "meeting_id": row[3],
                "user": row[4],
                "details": _decode_details(row[5]),
            }
            for row in rows
        ]

        return entries, total
