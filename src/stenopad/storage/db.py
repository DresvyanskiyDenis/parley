from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiosqlite


class Database:
    """Async SQLite database wrapper."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self.conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        """Open database connection and configure pragmas."""
        self.conn = await aiosqlite.connect(self.path)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.execute("PRAGMA foreign_keys=ON")
        await self.conn.execute("PRAGMA journal_mode=WAL")
        await self.conn.commit()

    async def close(self) -> None:
        """Close database connection."""
        if self.conn:
            await self.conn.close()
            self.conn = None

    async def apply_schema(self) -> None:
        """Apply the database schema from schema.sql."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        schema_path = Path(__file__).parent / "schema.sql"
        schema_sql = schema_path.read_text()
        await self.conn.executescript(schema_sql)
        await self.conn.commit()
        await self._migrate()

    async def _migrate(self) -> None:
        """Idempotent migrations for users with an older DB.

        Keep this list append-only — never DROP/RENAME without a real migration.
        """
        if not self.conn:
            raise RuntimeError("Database not connected")
        await self._add_column_if_missing("transcripts", "words_json", "TEXT")
        await self._add_column_if_missing("meetings", "is_anonymised", "INTEGER NOT NULL DEFAULT 0")
        await self._migrate_speakers_composite_pk()
        await self._migrate_fts_external_content_triggers()
        await self._migrate_summaries_template_fk()

    async def _migrate_speakers_composite_pk(self) -> None:
        """Migrate speakers.PRIMARY KEY from `speaker_id` to `(meeting_id, speaker_id)`.

        Pyannote reuses SPEAKER_00/01/... across recordings, so a single-column
        PK silently overwrote prior meetings' speaker rows. Safe to drop the
        old table here because speakers was never written by any handler
        before the §5.10 wiring landed in this commit — any pre-existing rows
        are local dev artefacts.
        """
        if not self.conn:
            raise RuntimeError("Database not connected")
        async with self.conn.execute("PRAGMA table_info(speakers)") as cursor:
            cols = list(await cursor.fetchall())
        if not cols:
            return  # Table missing entirely — apply_schema will create it fresh.
        pk_cols = {row[1] for row in cols if row[5] > 0}
        if pk_cols == {"meeting_id", "speaker_id"}:
            return  # Already migrated.
        await self.conn.execute("DROP TABLE speakers")
        await self.conn.execute(
            "CREATE TABLE speakers ("
            "speaker_id TEXT NOT NULL, "
            "meeting_id TEXT NOT NULL, "
            "label TEXT, "
            "metadata TEXT, "
            "PRIMARY KEY (meeting_id, speaker_id), "
            "FOREIGN KEY (meeting_id) REFERENCES meetings(meeting_id) ON DELETE CASCADE"
            ")"
        )
        await self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_speakers_meeting ON speakers(meeting_id)"
        )
        await self.conn.commit()

    async def _migrate_fts_external_content_triggers(self) -> None:
        """Replace the buggy external-content FTS5 sync triggers + rebuild indexes.

        The original transcripts_au/ad + summaries_au/ad triggers synced the FTS5
        index with a plain `DELETE FROM <fts> WHERE rowid = old.rowid`. That
        corrupts an external-content FTS5 index ("database disk image is
        malformed") because FTS can't read the old content from the changed/gone
        base row — surfacing as a silent anonymise persistence failure that left
        raw PII on disk while is_anonymised was True (problems.md #28). schema.sql
        now creates the correct triggers (the 'delete' command carries old.content),
        but existing DBs still have the buggy ones (CREATE TRIGGER IF NOT EXISTS is
        a no-op when they already exist). Detect them by their SQL, drop all four,
        recreate the correct versions, and rebuild both indexes to clear any
        corruption already written.
        """
        if not self.conn:
            raise RuntimeError("Database not connected")
        async with self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'trigger' "
            "AND name IN ('transcripts_au', 'transcripts_ad', 'summaries_au', 'summaries_ad') "
            "AND (sql LIKE '%DELETE FROM transcripts_fts WHERE rowid%' "
            "     OR sql LIKE '%DELETE FROM summaries_fts WHERE rowid%')"
        ) as cursor:
            buggy = [r[0] for r in await cursor.fetchall()]
        if not buggy:
            return  # Already migrated, or a fresh DB built from the fixed schema.
        for name in ("transcripts_au", "transcripts_ad", "summaries_au", "summaries_ad"):
            await self.conn.execute(f"DROP TRIGGER IF EXISTS {name}")
        await self.conn.executescript("""
            CREATE TRIGGER transcripts_ad AFTER DELETE ON transcripts BEGIN
                INSERT INTO transcripts_fts(transcripts_fts, rowid, content, meeting_id)
                VALUES ('delete', old.rowid, old.content, old.meeting_id);
            END;
            CREATE TRIGGER transcripts_au AFTER UPDATE ON transcripts BEGIN
                INSERT INTO transcripts_fts(transcripts_fts, rowid, content, meeting_id)
                VALUES ('delete', old.rowid, old.content, old.meeting_id);
                INSERT INTO transcripts_fts(rowid, content, meeting_id)
                VALUES (new.rowid, new.content, new.meeting_id);
            END;
            CREATE TRIGGER summaries_ad AFTER DELETE ON summaries BEGIN
                INSERT INTO summaries_fts(summaries_fts, rowid, content, meeting_id)
                VALUES ('delete', old.rowid, old.content, old.meeting_id);
            END;
            CREATE TRIGGER summaries_au AFTER UPDATE ON summaries BEGIN
                INSERT INTO summaries_fts(summaries_fts, rowid, content, meeting_id)
                VALUES ('delete', old.rowid, old.content, old.meeting_id);
                INSERT INTO summaries_fts(rowid, content, meeting_id)
                VALUES (new.rowid, new.content, new.meeting_id);
            END;
            """)
        # Clear any index corruption written by the old triggers.
        await self.conn.execute("INSERT INTO transcripts_fts(transcripts_fts) VALUES ('rebuild')")
        await self.conn.execute("INSERT INTO summaries_fts(summaries_fts) VALUES ('rebuild')")
        await self.conn.commit()

    async def _migrate_summaries_template_fk(self) -> None:
        """Change summaries.template_id FK to ON DELETE SET NULL and make it nullable.

        Old schema: ON DELETE RESTRICT + NOT NULL → crash on boot when reconcile_builtins
        tries to prune a built-in template still referenced by a summary.
        New schema: ON DELETE SET NULL + nullable → template can be deleted, summary preserved.
        """
        if not self.conn:
            raise RuntimeError("Database not connected")
        # Check current FK constraint
        async with self.conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='summaries'"
        ) as cursor:
            row = await cursor.fetchone()
        if not row or not row[0]:
            return  # Table missing entirely.
        create_sql = row[0]
        if "ON DELETE SET NULL" in create_sql:
            return  # Already migrated.
        # Recreate table with new FK. SQLite doesn't support ALTER CONSTRAINT,
        # so we must recreate. Safe because summary data is preserved.
        await self.conn.execute("PRAGMA foreign_keys=OFF")
        await self.conn.execute("BEGIN")
        await self.conn.execute("ALTER TABLE summaries RENAME TO summaries_old")
        await self.conn.execute(
            "CREATE TABLE summaries ("
            "summary_id TEXT PRIMARY KEY, "
            "meeting_id TEXT NOT NULL, "
            "template_id TEXT, "
            "content TEXT NOT NULL, "
            "model_id TEXT, "
            "backend TEXT, "
            "created_at TEXT NOT NULL, "
            "FOREIGN KEY (meeting_id) REFERENCES meetings(meeting_id) ON DELETE CASCADE, "
            "FOREIGN KEY (template_id) REFERENCES templates(template_id) ON DELETE SET NULL"
            ")"
        )
        await self.conn.execute(
            "INSERT INTO summaries (summary_id, meeting_id, template_id, content, model_id, backend, created_at) "
            "SELECT summary_id, meeting_id, template_id, content, model_id, backend, created_at FROM summaries_old"
        )
        await self.conn.execute("DROP TABLE summaries_old")
        # Recreate indexes and triggers
        await self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_summaries_meeting ON summaries(meeting_id)"
        )
        await self.conn.execute(
            "CREATE TRIGGER summaries_ai AFTER INSERT ON summaries BEGIN "
            "INSERT INTO summaries_fts(rowid, content, meeting_id) "
            "VALUES (new.rowid, new.content, new.meeting_id); "
            "END"
        )
        await self.conn.execute(
            "CREATE TRIGGER summaries_ad AFTER DELETE ON summaries BEGIN "
            "INSERT INTO summaries_fts(summaries_fts, rowid, content, meeting_id) "
            "VALUES ('delete', old.rowid, old.content, old.meeting_id); "
            "END"
        )
        await self.conn.execute(
            "CREATE TRIGGER summaries_au AFTER UPDATE ON summaries BEGIN "
            "INSERT INTO summaries_fts(summaries_fts, rowid, content, meeting_id) "
            "VALUES ('delete', old.rowid, old.content, old.meeting_id); "
            "INSERT INTO summaries_fts(rowid, content, meeting_id) "
            "VALUES (new.rowid, new.content, new.meeting_id); "
            "END"
        )
        await self.conn.execute("COMMIT")
        await self.conn.execute("PRAGMA foreign_keys=ON")

    async def _add_column_if_missing(self, table: str, column: str, decl: str) -> None:
        if not self.conn:
            raise RuntimeError("Database not connected")
        async with self.conn.execute(f"PRAGMA table_info({table})") as cursor:
            cols = {row[1] for row in await cursor.fetchall()}
        if column in cols:
            return
        await self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
        await self.conn.commit()

    # Meeting CRUD
    async def create_meeting(
        self, meeting_id: str, title: str, metadata: dict[str, Any] | None = None
    ) -> None:
        """Create a new meeting."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        now = datetime.now(UTC).isoformat()
        metadata_json = json.dumps(metadata) if metadata else None
        await self.conn.execute(
            "INSERT INTO meetings (meeting_id, title, created_at, metadata) VALUES (?, ?, ?, ?)",
            (meeting_id, title, now, metadata_json),
        )
        await self.conn.commit()

    async def get_meeting(self, meeting_id: str) -> dict[str, Any] | None:
        """Get a meeting by ID."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        async with self.conn.execute(
            "SELECT * FROM meetings WHERE meeting_id = ?", (meeting_id,)
        ) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def list_meetings(self, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        """List meetings with pagination."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        async with self.conn.execute(
            "SELECT * FROM meetings ORDER BY created_at DESC LIMIT ? OFFSET ?", (limit, offset)
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def count_meetings(self) -> int:
        """Count total meetings."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        async with self.conn.execute("SELECT COUNT(*) FROM meetings") as cursor:
            row = await cursor.fetchone()
            return row[0] if row else 0

    async def delete_meeting(self, meeting_id: str) -> int:
        """Delete a meeting and all related records (cascade).
        Returns the number of rows deleted (0 if not found, 1 if deleted)."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        async with self.conn.execute(
            "DELETE FROM meetings WHERE meeting_id = ?", (meeting_id,)
        ) as cursor:
            await self.conn.commit()
            return cursor.rowcount

    # Recording CRUD
    async def create_recording(
        self,
        recording_id: str,
        meeting_id: str,
        audio_path: str,
        duration_seconds: float | None = None,
    ) -> None:
        """Persist the path to the WAV file produced by a recording session."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        now = datetime.now(UTC).isoformat()
        await self.conn.execute(
            "INSERT INTO recordings (recording_id, meeting_id, audio_path, duration_seconds, created_at) VALUES (?, ?, ?, ?, ?)",
            (recording_id, meeting_id, audio_path, duration_seconds, now),
        )
        if duration_seconds is not None:
            await self.conn.execute(
                "UPDATE meetings SET duration_seconds = ? WHERE meeting_id = ?",
                (duration_seconds, meeting_id),
            )
        await self.conn.commit()

    async def get_recording(self, meeting_id: str) -> dict[str, Any] | None:
        """Get the latest recording for a meeting (most recent created_at)."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        async with self.conn.execute(
            "SELECT * FROM recordings WHERE meeting_id = ? ORDER BY created_at DESC LIMIT 1",
            (meeting_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def list_speakers(self, meeting_id: str) -> list[dict[str, Any]]:
        """List all speakers attached to a meeting."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        async with self.conn.execute(
            "SELECT * FROM speakers WHERE meeting_id = ?", (meeting_id,)
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def upsert_speaker(
        self, speaker_id: str, meeting_id: str, label: str | None = None
    ) -> None:
        """Insert-or-replace a speaker row. Idempotent — re-running diarization on
        the same meeting overwrites the existing row without error."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        await self.conn.execute(
            "INSERT OR REPLACE INTO speakers (speaker_id, meeting_id, label) VALUES (?, ?, ?)",
            (speaker_id, meeting_id, label),
        )
        await self.conn.commit()

    # Transcript CRUD
    async def create_transcript(
        self,
        transcript_id: str,
        meeting_id: str,
        content: str,
        language: str | None = None,
        model_id: str | None = None,
        words_json: str | None = None,
    ) -> None:
        """Create a new transcript. `words_json` is the serialized [{text,start,end}]."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        now = datetime.now(UTC).isoformat()
        await self.conn.execute(
            "INSERT INTO transcripts (transcript_id, meeting_id, content, language, model_id, created_at, words_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (transcript_id, meeting_id, content, language, model_id, now, words_json),
        )
        await self.conn.commit()

    async def get_transcript(self, meeting_id: str) -> dict[str, Any] | None:
        """Get the latest transcript for a meeting."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        async with self.conn.execute(
            "SELECT * FROM transcripts WHERE meeting_id = ? ORDER BY created_at DESC LIMIT 1",
            (meeting_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def update_transcript(
        self,
        meeting_id: str,
        content: str,
        words_json: str | None = None,
    ) -> int:
        """Overwrite the latest transcript row for a meeting in place.

        Used by anonymise to replace raw text with the redacted version, so the
        raw transcript bytes never sit in a separate row on disk. Returns the
        rowcount (0 if no transcript existed). The transcripts_au FTS5 trigger
        keeps the search index in sync — it uses the external-content 'delete'
        command (see schema.sql + problems.md #28), which is correct and safe
        under WAL.
        """
        if not self.conn:
            raise RuntimeError("Database not connected")

        async with self.conn.execute(
            """SELECT transcript_id FROM transcripts
               WHERE meeting_id = ?
               ORDER BY created_at DESC
               LIMIT 1""",
            (meeting_id,),
        ) as cursor:
            row = await cursor.fetchone()

        if not row:
            return 0  # No transcript to update

        async with self.conn.execute(
            "UPDATE transcripts SET content = ?, words_json = ? WHERE transcript_id = ?",
            (content, words_json, row[0]),
        ) as cursor:
            rowcount = cursor.rowcount

        await self.conn.commit()
        return rowcount

    async def set_meeting_anonymised(self, meeting_id: str, value: bool = True) -> None:
        """Mark the meeting as anonymised (sets the is_anonymised flag)."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        await self.conn.execute(
            "UPDATE meetings SET is_anonymised = ? WHERE meeting_id = ?",
            (1 if value else 0, meeting_id),
        )
        await self.conn.commit()

    # Summary CRUD
    async def create_summary(
        self,
        summary_id: str,
        meeting_id: str,
        template_id: str,
        content: str,
        model_id: str | None = None,
        backend: str | None = None,
    ) -> None:
        """Create a new summary."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        now = datetime.now(UTC).isoformat()
        await self.conn.execute(
            "INSERT INTO summaries (summary_id, meeting_id, template_id, content, model_id, backend, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (summary_id, meeting_id, template_id, content, model_id, backend, now),
        )
        await self.conn.commit()

    async def list_summaries(self, meeting_id: str) -> list[dict[str, Any]]:
        """List all summaries for a meeting."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        async with self.conn.execute(
            "SELECT * FROM summaries WHERE meeting_id = ? ORDER BY created_at DESC", (meeting_id,)
        ) as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    # Template CRUD
    async def create_template(
        self,
        template_id: str,
        name: str,
        system_prompt: str,
        description: str = "",
        language: str = "en",
        model_id: str | None = None,
        backend: str | None = None,
        is_builtin: bool = False,
    ) -> None:
        """Create or update a template."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        now = datetime.now(UTC).isoformat()
        await self.conn.execute(
            """
            INSERT INTO templates (template_id, name, description, system_prompt, language, model_id, backend, is_builtin, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(template_id) DO UPDATE SET
                name = excluded.name,
                description = excluded.description,
                system_prompt = excluded.system_prompt,
                language = excluded.language,
                model_id = excluded.model_id,
                backend = excluded.backend,
                updated_at = excluded.updated_at
            """,
            (
                template_id,
                name,
                description,
                system_prompt,
                language,
                model_id,
                backend,
                int(is_builtin),
                now,
                now,
            ),
        )
        await self.conn.commit()

    async def get_template(self, template_id: str) -> dict[str, Any] | None:
        """Get a template by ID."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        async with self.conn.execute(
            "SELECT * FROM templates WHERE template_id = ?", (template_id,)
        ) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def list_templates(self) -> list[dict[str, Any]]:
        """List all templates."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        async with self.conn.execute("SELECT * FROM templates ORDER BY name") as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]

    async def delete_template(self, template_id: str) -> None:
        """Delete a template."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        await self.conn.execute(
            "DELETE FROM templates WHERE template_id = ? AND is_builtin = 0", (template_id,)
        )
        await self.conn.commit()

    async def delete_all_custom_templates(self) -> None:
        """Delete all custom (non-builtin) templates."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        await self.conn.execute("DELETE FROM templates WHERE is_builtin = 0")
        await self.conn.commit()

    # Settings CRUD
    async def get_setting(self, key: str) -> str | None:
        """Get a setting value."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        async with self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)) as cursor:
            row = await cursor.fetchone()
            return row[0] if row else None

    async def set_setting(self, key: str, value: str) -> None:
        """Set a setting value."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        now = datetime.now(UTC).isoformat()
        await self.conn.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (key, value, now),
        )
        await self.conn.commit()

    # Audit log
    async def add_audit_log(
        self,
        event_type: str,
        user: str,
        meeting_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Add an audit log entry."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        now = datetime.now(UTC).isoformat()
        details_json = json.dumps(details) if details else None
        await self.conn.execute(
            "INSERT INTO audit_log (timestamp, event_type, meeting_id, user, details) VALUES (?, ?, ?, ?, ?)",
            (now, event_type, meeting_id, user, details_json),
        )
        await self.conn.commit()

    # Search
    async def search(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        """Search transcripts and summaries using FTS5."""
        if not self.conn:
            raise RuntimeError("Database not connected")
        if not query.strip():
            return []

        # Escape FTS5 special characters by quoting the query
        safe = '"' + query.replace('"', '""') + '"'

        from stenopad.storage.search import SEARCH_SQL

        async with self.conn.execute(SEARCH_SQL, (safe, safe, limit)) as cursor:
            rows = await cursor.fetchall()
        return [dict(row) for row in rows]
