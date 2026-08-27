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
async def test_ping_pong(tmp_path: Path, tmp_db: Database) -> None:
    """Test ping/pong IPC."""
    socket_path = Path(f"/tmp/test-{uuid.uuid4().hex[:8]}.sock")

    audit = AuditLogger(tmp_db)
    jobs = JobManager()
    dispatcher = Dispatcher(tmp_db, audit, jobs)

    async def client_handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await handle_client(reader, writer, dispatcher)

    server = await asyncio.start_unix_server(client_handler, path=str(socket_path))

    async def test_client() -> None:
        reader, writer = await asyncio.open_unix_connection(str(socket_path))

        writer.write(b'{"type":"ping"}\n')
        await writer.drain()

        line = await reader.readline()
        response = json.loads(line)
        assert response["type"] == "pong"

        writer.close()
        await writer.wait_closed()

    async with server:
        await asyncio.wait_for(test_client(), timeout=5.0)

    server.close()
    await server.wait_closed()
    if socket_path.exists():
        socket_path.unlink()


@pytest.mark.asyncio
async def test_transcribe_progress(tmp_path: Path, tmp_db: Database) -> None:
    """Test transcribe error handling when audio file doesn't exist."""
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
            "type": "transcribe",
            "audio_path": "/tmp/definitely-not-here.wav",
            "meeting_id": "test-meeting",
        }
        writer.write((json.dumps(request) + "\n").encode())
        await writer.drain()

        # Expect an error response (either AUDIO_NOT_FOUND or MODEL_NOT_FOUND)
        line = await asyncio.wait_for(reader.readline(), timeout=2.0)
        response = json.loads(line)

        assert response["type"] == "error"
        assert response.get("error_code") in ["AUDIO_NOT_FOUND", "MODEL_NOT_FOUND"]

        writer.close()
        await writer.wait_closed()

    async with server:
        await asyncio.wait_for(test_client(), timeout=10.0)

    server.close()
    await server.wait_closed()
    if socket_path.exists():
        socket_path.unlink()


@pytest.mark.asyncio
async def test_unknown_type(tmp_path: Path, tmp_db: Database) -> None:
    """Test handling of unknown message type."""
    socket_path = Path(f"/tmp/test-{uuid.uuid4().hex[:8]}.sock")

    audit = AuditLogger(tmp_db)
    jobs = JobManager()
    dispatcher = Dispatcher(tmp_db, audit, jobs)

    async def client_handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await handle_client(reader, writer, dispatcher)

    server = await asyncio.start_unix_server(client_handler, path=str(socket_path))

    async def test_client() -> None:
        reader, writer = await asyncio.open_unix_connection(str(socket_path))

        writer.write(b'{"type":"unknown_type"}\n')
        await writer.drain()

        line = await reader.readline()
        response = json.loads(line)
        assert response["type"] == "error"

        writer.close()
        await writer.wait_closed()

    async with server:
        await asyncio.wait_for(test_client(), timeout=5.0)

    server.close()
    await server.wait_closed()
    if socket_path.exists():
        socket_path.unlink()
