-- Meetings table
CREATE TABLE IF NOT EXISTS meetings (
    meeting_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    duration_seconds REAL,
    metadata TEXT,
    is_anonymised INTEGER NOT NULL DEFAULT 0
);

-- Recordings table
CREATE TABLE IF NOT EXISTS recordings (
    recording_id TEXT PRIMARY KEY,
    meeting_id TEXT NOT NULL,
    audio_path TEXT NOT NULL,
    duration_seconds REAL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (meeting_id) REFERENCES meetings(meeting_id) ON DELETE CASCADE
);

-- Transcripts table
CREATE TABLE IF NOT EXISTS transcripts (
    transcript_id TEXT PRIMARY KEY,
    meeting_id TEXT NOT NULL,
    content TEXT NOT NULL,
    language TEXT,
    model_id TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (meeting_id) REFERENCES meetings(meeting_id) ON DELETE CASCADE
);

-- FTS5 virtual table for transcripts
CREATE VIRTUAL TABLE IF NOT EXISTS transcripts_fts USING fts5(
    content,
    meeting_id UNINDEXED,
    content='transcripts',
    content_rowid='rowid'
);

-- Trigger to keep FTS5 in sync with transcripts
CREATE TRIGGER IF NOT EXISTS transcripts_ai AFTER INSERT ON transcripts BEGIN
    INSERT INTO transcripts_fts(rowid, content, meeting_id)
    VALUES (new.rowid, new.content, new.meeting_id);
END;

-- External-content FTS5 tables MUST be kept in sync with the special 'delete'
-- command (which carries the OLD column values so FTS can recompute and remove
-- the right tokens). A plain `DELETE FROM transcripts_fts WHERE rowid = ...`
-- corrupts the index ("database disk image is malformed") because FTS tries to
-- read the content from the (already-changed / already-gone) base row. See #28.
CREATE TRIGGER IF NOT EXISTS transcripts_ad AFTER DELETE ON transcripts BEGIN
    INSERT INTO transcripts_fts(transcripts_fts, rowid, content, meeting_id)
    VALUES ('delete', old.rowid, old.content, old.meeting_id);
END;

CREATE TRIGGER IF NOT EXISTS transcripts_au AFTER UPDATE ON transcripts BEGIN
    INSERT INTO transcripts_fts(transcripts_fts, rowid, content, meeting_id)
    VALUES ('delete', old.rowid, old.content, old.meeting_id);
    INSERT INTO transcripts_fts(rowid, content, meeting_id)
    VALUES (new.rowid, new.content, new.meeting_id);
END;

-- Summaries table
CREATE TABLE IF NOT EXISTS summaries (
    summary_id TEXT PRIMARY KEY,
    meeting_id TEXT NOT NULL,
    template_id TEXT,
    content TEXT NOT NULL,
    model_id TEXT,
    backend TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (meeting_id) REFERENCES meetings(meeting_id) ON DELETE CASCADE,
    FOREIGN KEY (template_id) REFERENCES templates(template_id) ON DELETE SET NULL
);

-- FTS5 virtual table for summaries
CREATE VIRTUAL TABLE IF NOT EXISTS summaries_fts USING fts5(
    content,
    meeting_id UNINDEXED,
    content='summaries',
    content_rowid='rowid'
);

-- Trigger to keep FTS5 in sync with summaries
CREATE TRIGGER IF NOT EXISTS summaries_ai AFTER INSERT ON summaries BEGIN
    INSERT INTO summaries_fts(rowid, content, meeting_id)
    VALUES (new.rowid, new.content, new.meeting_id);
END;

CREATE TRIGGER IF NOT EXISTS summaries_ad AFTER DELETE ON summaries BEGIN
    INSERT INTO summaries_fts(summaries_fts, rowid, content, meeting_id)
    VALUES ('delete', old.rowid, old.content, old.meeting_id);
END;

CREATE TRIGGER IF NOT EXISTS summaries_au AFTER UPDATE ON summaries BEGIN
    INSERT INTO summaries_fts(summaries_fts, rowid, content, meeting_id)
    VALUES ('delete', old.rowid, old.content, old.meeting_id);
    INSERT INTO summaries_fts(rowid, content, meeting_id)
    VALUES (new.rowid, new.content, new.meeting_id);
END;

-- Speakers table
-- Composite PK: pyannote always emits SPEAKER_00/01/... so speaker_id alone
-- collides across meetings; per-meeting scoping keeps each recording's
-- speakers isolated.
CREATE TABLE IF NOT EXISTS speakers (
    speaker_id TEXT NOT NULL,
    meeting_id TEXT NOT NULL,
    label TEXT,
    metadata TEXT,
    PRIMARY KEY (meeting_id, speaker_id),
    FOREIGN KEY (meeting_id) REFERENCES meetings(meeting_id) ON DELETE CASCADE
);

-- Templates table
CREATE TABLE IF NOT EXISTS templates (
    template_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    system_prompt TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'en',
    model_id TEXT,
    backend TEXT,
    is_builtin INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Settings table
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Audit log table
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    event_type TEXT NOT NULL,
    meeting_id TEXT,
    user TEXT NOT NULL,
    details TEXT,
    FOREIGN KEY (meeting_id) REFERENCES meetings(meeting_id) ON DELETE SET NULL
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_recordings_meeting ON recordings(meeting_id);
CREATE INDEX IF NOT EXISTS idx_transcripts_meeting ON transcripts(meeting_id);
CREATE INDEX IF NOT EXISTS idx_summaries_meeting ON summaries(meeting_id);
CREATE INDEX IF NOT EXISTS idx_speakers_meeting ON speakers(meeting_id);
CREATE INDEX IF NOT EXISTS idx_audit_meeting ON audit_log(meeting_id);
CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON audit_log(timestamp);
