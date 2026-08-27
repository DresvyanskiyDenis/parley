"""Unit tests for delete_meeting handler."""

from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path

import pytest

from stenopad.audit.logger import AuditLogger
from stenopad.sidecar.dispatcher import Dispatcher
from stenopad.sidecar.jobs import JobManager
from stenopad.sidecar.server import handle_client
from stenopad.storage.db import Database


@pytest.mark.asyncio
async def test_delete_meeting_success(tmp_path: Path, tmp_db: Database) -> None:
    """Delete an existing meeting."""
    socket_path = Path(f"/tmp/test-{uuid.uuid4().hex[:8]}.sock")

    # Create a meeting first
    await tmp_db.create_meeting("test-meeting-1", "Test Meeting")

    audit = AuditLogger(tmp_db)
    jobs = JobManager()
    dispatcher = Dispatcher(tmp_db, audit, jobs)

    async def client_handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await handle_client(reader, writer, dispatcher)

    server = await asyncio.start_unix_server(client_handler, path=str(socket_path))

    async def test_client() -> None:
        reader, writer = await asyncio.open_unix_connection(str(socket_path))

        request = {
            "type": "delete_meeting",
            "job_id": "test-job-1",
            "meeting_id": "test-meeting-1",
        }
        writer.write((json.dumps(request) + "\n").encode())
        await writer.drain()

        line = await asyncio.wait_for(reader.readline(), timeout=2.0)
        response = json.loads(line)

        assert response["type"] == "meeting_deleted"
        assert response["meeting_id"] == "test-meeting-1"
        assert response["job_id"] == "test-job-1"

        # Verify meeting is gone
        meeting = await tmp_db.get_meeting("test-meeting-1")
        assert meeting is None

        writer.close()
        await writer.wait_closed()

    async with server:
        await asyncio.wait_for(test_client(), timeout=5.0)

    server.close()
    await server.wait_closed()
    if socket_path.exists():
        socket_path.unlink()


@pytest.mark.asyncio
async def test_delete_meeting_not_found(tmp_path: Path, tmp_db: Database) -> None:
    """Delete a non-existent meeting returns MEETING_NOT_FOUND error."""
    socket_path = Path(f"/tmp/test-{uuid.uuid4().hex[:8]}.sock")

    audit = AuditLogger(tmp_db)
    jobs = JobManager()
    dispatcher = Dispatcher(tmp_db, audit, jobs)

    async def client_handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await handle_client(reader, writer, dispatcher)

    server = await asyncio.start_unix_server(client_handler, path=str(socket_path))

    async def test_client() -> None:
        reader, writer = await asyncio.open_unix_connection(str(socket_path))

        request = {
            "type": "delete_meeting",
            "job_id": "test-job-2",
            "meeting_id": "nonexistent-meeting",
        }
        writer.write((json.dumps(request) + "\n").encode())
        await writer.drain()

        line = await asyncio.wait_for(reader.readline(), timeout=2.0)
        response = json.loads(line)

        assert response["type"] == "error"
        assert response["error_code"] == "MEETING_NOT_FOUND"
        assert response["job_id"] == "test-job-2"

        writer.close()
        await writer.wait_closed()

    async with server:
        await asyncio.wait_for(test_client(), timeout=5.0)

    server.close()
    await server.wait_closed()
    if socket_path.exists():
        socket_path.unlink()


@pytest.mark.asyncio
async def test_delete_meeting_cascade(tmp_path: Path, tmp_db: Database) -> None:
    """Deleting a meeting also deletes related transcripts (cascade)."""
    socket_path = Path(f"/tmp/test-{uuid.uuid4().hex[:8]}.sock")

    # Create meeting and transcript
    await tmp_db.create_meeting("test-meeting-3", "Test Meeting with Transcript")
    await tmp_db.create_transcript(
        transcript_id="test-transcript-1",
        meeting_id="test-meeting-3",
        content="This is a test transcript.",
        language="en",
        model_id="test-model",
    )

    # Verify transcript exists
    transcript_before = await tmp_db.get_transcript("test-meeting-3")
    assert transcript_before is not None

    audit = AuditLogger(tmp_db)
    jobs = JobManager()
    dispatcher = Dispatcher(tmp_db, audit, jobs)

    async def client_handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await handle_client(reader, writer, dispatcher)

    server = await asyncio.start_unix_server(client_handler, path=str(socket_path))

    async def test_client() -> None:
        reader, writer = await asyncio.open_unix_connection(str(socket_path))

        request = {
            "type": "delete_meeting",
            "job_id": "test-job-3",
            "meeting_id": "test-meeting-3",
        }
        writer.write((json.dumps(request) + "\n").encode())
        await writer.drain()

        line = await asyncio.wait_for(reader.readline(), timeout=2.0)
        response = json.loads(line)

        assert response["type"] == "meeting_deleted"
        assert response["meeting_id"] == "test-meeting-3"

        # Verify meeting and transcript are gone
        meeting = await tmp_db.get_meeting("test-meeting-3")
        assert meeting is None
        transcript_after = await tmp_db.get_transcript("test-meeting-3")
        assert transcript_after is None

        writer.close()
        await writer.wait_closed()

    async with server:
        await asyncio.wait_for(test_client(), timeout=5.0)

    server.close()
    await server.wait_closed()
    if socket_path.exists():
        socket_path.unlink()
