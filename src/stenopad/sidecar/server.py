from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

# Route Python's HTTPS stack through the macOS keychain *before* httpx/urllib3
# initialise their default SSL contexts. Without this, the package ships but
# does nothing — the corporate MITM root lives in the keychain only, so GLiNER /
# HuggingFace downloads fail with SSL_CERTIFICATE_VERIFY_FAILED.
try:
    import truststore

    truststore.inject_into_ssl()
except ImportError:  # pragma: no cover — truststore is in our deps; missing means dev shell
    pass


def _wire_bundled_hf_cache() -> None:
    """Point huggingface_hub at the pre-downloaded gated models so pyannote
    never reaches HF on the user's machine. Must run before pyannote imports.

    - Bundled binary (PyInstaller --onefile): models live at <_MEIPASS>/hf_hub.
    - Dev tree: optional <repo>/vendor/hf_hub created by `make bundle-pyannote`.

    No-op when neither directory is present — pyannote will then fall back to
    the user's own HF cache + token, which is the only viable path until the
    models get vendored.
    """

    def _apply(cache: Path) -> None:
        # Only scope this to pyannote — whisper/parakeet/gliner all live in
        # the user's own ~/.cache/huggingface and must remain reachable.
        # Setting HF_HUB_CACHE here would point those lookups at our bundle
        # too, where they don't exist, and break first-run model downloads.
        os.environ["PYANNOTE_CACHE"] = str(cache)

    if getattr(sys, "frozen", False):
        bundled = Path(getattr(sys, "_MEIPASS", "")) / "hf_hub"
        if bundled.exists():
            _apply(bundled)
        return
    # Dev mode — repo root is .../src/stenopad/sidecar/server.py → up 4
    repo_cache = Path(__file__).resolve().parents[3] / "vendor" / "hf_hub"
    if repo_cache.exists():
        _apply(repo_cache)


_wire_bundled_hf_cache()

import click
from pydantic import TypeAdapter, ValidationError

from stenopad.audit.logger import AuditLogger
from stenopad.config.paths import ensure_layout, short_socket_path
from stenopad.models.messages import ErrorEvent, IncomingMessage, OutgoingMessage
from stenopad.sidecar.dispatcher import Dispatcher
from stenopad.sidecar.jobs import JobManager
from stenopad.sidecar.lifecycle import graceful_shutdown, setup_signal_handlers
from stenopad.storage.db import Database
from stenopad.templates import TemplateManager

incoming_adapter: TypeAdapter[IncomingMessage] = TypeAdapter(IncomingMessage)


def _enable_mock_mode() -> None:
    """Enable mock mode by monkeypatching backend resolution."""
    os.environ["STENOPAD_MOCK"] = "1"

    # Monkeypatch get_backend to always return MockBackend
    # Must patch both the module and the handlers import site
    from stenopad import summarize
    from stenopad.sidecar import handlers
    from stenopad.summarize.mock import MockBackend

    def mock_get_backend(name: str, **kwargs: Any) -> MockBackend:
        return MockBackend()

    summarize.get_backend = mock_get_backend
    handlers.get_backend = mock_get_backend  # type: ignore[attr-defined]

    # Monkeypatch ML model classes in handlers to be no-ops
    from stenopad.sidecar import handlers

    class NoOpWhisperTranscriber:
        def __init__(self, model_id: str, vocab: list[str]) -> None:
            pass

        async def transcribe(
            self,
            audio_path: Path,
            language: str,
            vocab_boost: list[str],
            on_progress: Any = None,
        ) -> dict[str, Any]:
            if on_progress:
                await on_progress(50.0, "mock")
            return {"words": [], "language": "en"}

    class NoOpPyannoteDiarizer:
        def __init__(self, model_id: str, hf_token: str | None = None) -> None:
            pass

        async def diarize(self, audio_path: Path, on_progress: Any = None) -> list[Any]:
            if on_progress:
                await on_progress(50.0, "mock")
            return []

    class NoOpGLiNERDetector:
        def __init__(self, model_id: str, threshold: float = 0.5) -> None:
            pass

        async def detect_persons(self, text: str) -> list[Any]:
            return []

    handlers.WhisperTranscriber = NoOpWhisperTranscriber  # type: ignore[attr-defined,assignment]
    handlers.PyannoteDiarizer = NoOpPyannoteDiarizer  # type: ignore[attr-defined,assignment]
    handlers.GLiNERDetector = NoOpGLiNERDetector  # type: ignore[attr-defined,assignment]


async def handle_client(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    dispatcher: Dispatcher,
) -> None:
    """Handle a single client connection."""

    async def send(msg: OutgoingMessage) -> None:
        """Send a message to the client."""
        line = msg.model_dump_json() + "\n"
        writer.write(line.encode())
        await writer.drain()

    try:
        while True:
            line = await reader.readline()
            if not line:
                break

            try:
                data = json.loads(line)
                request = incoming_adapter.validate_python(data)
                await dispatcher.dispatch(request, send)
            except ValidationError as e:
                error_msg = ErrorEvent(
                    error_code="VALIDATION_ERROR",
                    message="Invalid request",
                    details={"error": str(e)},
                )
                await send(error_msg)
            except Exception as e:
                error_msg = ErrorEvent(
                    error_code="INTERNAL_ERROR",
                    message=str(e),
                    details={"type": type(e).__name__},
                )
                await send(error_msg)

    except asyncio.CancelledError:
        pass
    finally:
        writer.close()
        await writer.wait_closed()


async def serve_stdio(db: Database) -> None:
    """Run the server over stdin/stdout."""
    audit = AuditLogger(db)
    jobs = JobManager()
    dispatcher = Dispatcher(db, audit, jobs)

    # Create a simple stdin/stdout wrapper
    # Read from stdin, write to stdout synchronously (blocking I/O wrapped in run_in_executor)
    loop = asyncio.get_running_loop()

    async def send(msg: OutgoingMessage) -> None:
        """Send a message to stdout."""
        line = msg.model_dump_json() + "\n"
        await loop.run_in_executor(None, sys.stdout.buffer.write, line.encode())
        await loop.run_in_executor(None, sys.stdout.buffer.flush)

    try:
        while True:
            line_bytes = await loop.run_in_executor(None, sys.stdin.buffer.readline)
            if not line_bytes:
                break

            try:
                data = json.loads(line_bytes)
                request = incoming_adapter.validate_python(data)
                await dispatcher.dispatch(request, send)
            except ValidationError as e:
                error_msg = ErrorEvent(
                    error_code="VALIDATION_ERROR",
                    message="Invalid request",
                    details={"error": str(e)},
                )
                await send(error_msg)
            except Exception as e:
                error_msg = ErrorEvent(
                    error_code="INTERNAL_ERROR",
                    message=str(e),
                    details={"type": type(e).__name__},
                )
                await send(error_msg)
    finally:
        await db.close()


async def serve(socket_path: Path, db: Database) -> None:
    """Bind the UDS, signal READY, then serve forever.

    READY must be emitted strictly AFTER start_unix_server returns: otherwise
    the parent (Tauri) races UnixStream::connect against our bind() and fails
    with "Failed to connect to Unix socket".
    """
    audit = AuditLogger(db)
    jobs = JobManager()
    dispatcher = Dispatcher(db, audit, jobs)

    shutdown_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    setup_signal_handlers(loop, shutdown_event)

    async def client_handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await handle_client(reader, writer, dispatcher)

    server = await asyncio.start_unix_server(client_handler, path=str(socket_path))

    # Socket is bound and listening. Safe to signal the parent now.
    print(f"READY socket={socket_path}", flush=True)

    try:
        async with server:
            await shutdown_event.wait()
    finally:
        await graceful_shutdown(server, db, socket_path)


@click.command()
@click.option(
    "--socket",
    type=click.Path(path_type=Path),
    envvar="STENOPAD_SOCKET",
    help="Unix domain socket path",
)
@click.option(
    "--mock",
    is_flag=True,
    default=False,
    help="Run in mock mode (no real ML models, MockBackend for summarization)",
)
@click.option(
    "--stdio",
    is_flag=True,
    default=False,
    help="Use stdin/stdout for IPC instead of Unix domain socket",
)
def main(socket: Path | None, mock: bool, stdio: bool) -> None:
    """Start the Stenopad sidecar server."""
    if mock:
        _enable_mock_mode()

    if not stdio and socket is None:
        socket = short_socket_path()

    layout = ensure_layout()
    db_path = layout["db"]

    # Hydrate the singleton from the previous run's persisted JSON before any
    # request handler runs. JS still pushes its localStorage on every launch
    # (App.tsx) and wins on conflict — this is belt-and-suspenders for the
    # case where that push fails or races the first request.
    from stenopad.config.settings import get_settings, persisted_settings_path

    applied = get_settings().load_overrides_from_disk(persisted_settings_path())
    if applied:
        # stderr, not stdout: in stdio mode stdout carries the JSON protocol,
        # and a stray log line there is parsed as a malformed message.
        print(f"loaded {len(applied)} persisted settings from disk", file=sys.stderr, flush=True)

    db = Database(db_path)

    async def run() -> None:
        await db.connect()
        await db.apply_schema()

        template_manager = TemplateManager(db)
        # reconcile_builtins both seeds an empty DB and prunes stale built-ins
        # from prior versions — e.g. a previous bundle shipped 5 built-ins, the
        # current one ships 2; without reconcile the old 3 hang around forever
        # and the user sees a 6-row list instead of 2.
        await template_manager.reconcile_builtins()

        if stdio:
            print("READY stdio=1", flush=True)
            await serve_stdio(db)
        else:
            assert socket is not None
            # READY is emitted by serve() after the socket is bound — moved
            # there to close the bind/connect race window.
            await serve(socket, db)

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
