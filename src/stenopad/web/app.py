"""FastAPI application: serves the SPA and bridges it to the sidecar.

Replaces the Tauri shell. The browser opens one WebSocket and speaks the
*existing* sidecar protocol over it — every `IncomingMessage` in
`stenopad.models.messages` is valid on the wire, and every
`OutgoingMessage` comes back unchanged. `Dispatcher`, `handlers`, `jobs`
and the whole ML stack are untouched.

Two message families are handled here rather than by the Dispatcher, because
they are shell concerns the Rust layer used to own:

* `recording_*` / `list_input_devices` — the native capture helper.
* `capture_mode` — tells the SPA whether the native helper is available or it
  has to record in the browser and upload the result.
* `reveal_in_finder` — a desktop affordance with no sidecar equivalent.
* `broadcast` — relays an app event to every open tab, which is how the
  recording popup and the main window stay in sync now that they are two
  browser windows rather than two Tauri webviews.

All answer with a uniform `web_ack` envelope carrying `result`.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import subprocess
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect, status
from fastapi.responses import FileResponse, JSONResponse
from pydantic import TypeAdapter, ValidationError

from stenopad.bundle import resource_root
from stenopad.llm import LlamaServer, set_active_base_url
from stenopad.audit.logger import AuditLogger
from stenopad.config.paths import ensure_layout
from stenopad.config.settings import get_settings, persisted_settings_path
from stenopad.models.messages import ErrorEvent, IncomingMessage, OutgoingMessage
from stenopad.sidecar.dispatcher import Dispatcher
from stenopad.sidecar.jobs import JobManager
from stenopad.storage.db import Database
from stenopad.templates import TemplateManager
from stenopad.web import audio as audio_helper
from stenopad.web.uploads import UploadError, UploadManager
from stenopad.web.security import (
    TOKEN_QUERY_PARAM,
    LocalhostGuard,
    OriginPolicy,
    require_token,
)

incoming_adapter: TypeAdapter[IncomingMessage] = TypeAdapter(IncomingMessage)

# Shell-level commands the Dispatcher knows nothing about.
WEB_COMMANDS = frozenset(
    {
        "capture_mode",
        "recording_start",
        "recording_pause",
        "recording_resume",
        "recording_stop",
        "list_input_devices",
        "reveal_in_finder",
        "broadcast",
    }
)

SPA_DIR = resource_root() / "web" / "dist"


class Hub:
    """Fan-out to every open browser tab.

    More than one tab is normal here — the recording overlay is a popup
    window, so it is a second client watching the same session.
    """

    def __init__(self) -> None:
        self._queues: set[asyncio.Queue[str]] = set()

    def register(self) -> asyncio.Queue[str]:
        queue: asyncio.Queue[str] = asyncio.Queue()
        self._queues.add(queue)
        return queue

    def unregister(self, queue: asyncio.Queue[str]) -> None:
        self._queues.discard(queue)

    def broadcast(self, payload: dict[str, Any]) -> None:
        line = json.dumps(payload)
        for queue in self._queues:
            queue.put_nowait(line)


def create_app(*, token: str, port: int) -> FastAPI:
    policy = OriginPolicy(token=token, port=port)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        layout = ensure_layout()

        # Same hydration order as the sidecar's `main()`: disk settings before
        # any handler runs; the SPA still pushes its own copy on boot and wins.
        get_settings().load_overrides_from_disk(persisted_settings_path())

        db = Database(layout["db"])
        await db.connect()
        await db.apply_schema()
        # Seeds an empty DB *and* prunes built-ins removed since the last
        # version — otherwise stale rows haunt the template dropdown.
        await TemplateManager(db).reconcile_builtins()

        hub = Hub()

        async def on_audio_event(event_type: str, data: dict[str, Any]) -> None:
            hub.broadcast({"type": "audio_event", "event": event_type, "data": data})

        app.state.layout = layout
        app.state.db = db
        app.state.hub = hub
        app.state.jobs = JobManager()
        app.state.dispatcher = Dispatcher(db, AuditLogger(db), app.state.jobs)
        app.state.audio = audio_helper.AudioHelper(on_audio_event)
        app.state.uploads = UploadManager(layout["audio"])

        settings = get_settings()
        app.state.llm = LlamaServer(
            external_base_url=settings.openai_base_url,
            repo_id=settings.llm_gguf_repo,
            filename=settings.llm_gguf_file,
            port=settings.llm_port,
        )
        if settings.llm_autostart:
            status = await app.state.llm.start()
            # Only a server we started ourselves overrides the configured URL;
            # an external one already *is* that URL.
            set_active_base_url(status.base_url if status.source == "spawned" else None)

        try:
            yield
        finally:
            await app.state.llm.shutdown()
            set_active_base_url(None)
            await app.state.audio.shutdown()
            await db.close()

    # No docs, no redoc, no schema: the route map is free reconnaissance for any
    # page that can reach us, and nothing here is a public API.
    app = FastAPI(
        title="Stenopad",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(LocalhostGuard, policy=policy)

    # ---------------------------------------------------------------- helpers

    def _resolve_under(root: Path, candidate: str) -> Path:
        """Reject any path that escapes `root` — the audio player and the
        Finder reveal both take a path straight from the client."""
        path = Path(candidate).expanduser().resolve()
        try:
            path.relative_to(root.resolve())
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Path outside app storage"
            ) from exc
        return path

    async def _handle_web_command(kind: str, message: dict[str, Any]) -> Any:
        """`message` is the whole envelope: these commands carry their fields
        at the top level, exactly like the sidecar's own request models."""
        helper: audio_helper.AudioHelper = app.state.audio
        layout: dict[str, Path] = app.state.layout
        hub: Hub = app.state.hub

        if kind == "capture_mode":
            # The SPA asks once at boot which recorder to drive. The native
            # helper is preferred wherever it exists: it is the only path that
            # can capture another app's audio on macOS.
            try:
                binary = audio_helper.resolve_binary()
            except audio_helper.AudioHelperError as exc:
                return {"mode": "browser", "reason": str(exc)}
            return {"mode": "native", "binary": str(binary)}
        if kind == "recording_start":
            # The client may name a meeting; it never chooses a filesystem
            # location. Keeping path construction server-side is what makes
            # the traversal guard above meaningful.
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            meeting_id = str(message.get("meeting_id") or stamp)
            output = layout["audio"] / f"{meeting_id}.wav"
            await helper.start(output, message.get("input_device_uid"))
            return {"path": str(output)}
        if kind == "recording_pause":
            await helper.pause()
            return None
        if kind == "recording_resume":
            await helper.resume()
            return None
        if kind == "recording_stop":
            await helper.stop()
            return None
        if kind == "list_input_devices":
            return await audio_helper.list_input_devices()
        if kind == "reveal_in_finder":
            path = _resolve_under(layout["root"], str(message.get("path", "")))
            subprocess.run(["open", "-R", str(path)], check=False)
            return None
        if kind == "broadcast":
            hub.broadcast(
                {
                    "type": "app_event",
                    "event": message.get("event"),
                    "payload": message.get("payload") or {},
                }
            )
            return None
        raise AssertionError(f"unreachable web command {kind!r}")

    # ------------------------------------------------------------- websocket

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        if not policy.check_token(websocket.query_params.get(TOKEN_QUERY_PARAM)):
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        # CORS does not cover WebSockets: a hostile page can open one, so the
        # Origin check is the only thing standing between us and it.
        if not policy.check_origin(websocket.headers.get("origin")):
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        await websocket.accept()
        hub: Hub = app.state.hub
        queue = hub.register()
        tasks: set[asyncio.Task[None]] = set()

        async def writer() -> None:
            while True:
                await websocket.send_text(await queue.get())

        def emit(payload: dict[str, Any]) -> None:
            queue.put_nowait(json.dumps(payload))

        async def send(message: OutgoingMessage) -> None:
            queue.put_nowait(message.model_dump_json())

        async def run_message(raw: dict[str, Any]) -> None:
            """One request, one task — a 40-minute transcription must not
            block the socket the progress bar is reading from. The Rust shell
            serialised these behind a global mutex; that is what deadlocked."""
            kind = raw.get("type")
            job_id = raw.get("job_id")
            try:
                if kind in WEB_COMMANDS:
                    result = await _handle_web_command(str(kind), raw)
                    emit({"type": "web_ack", "job_id": job_id, "result": result})
                    return
                request = incoming_adapter.validate_python(raw)
                await app.state.dispatcher.dispatch(request, send)
            except ValidationError as exc:
                await send(
                    ErrorEvent(
                        job_id=job_id,
                        error_code="VALIDATION_ERROR",
                        message="Invalid request",
                        details={"error": str(exc)},
                    )
                )
            except Exception as exc:  # noqa: BLE001 — surfaced to the UI, not swallowed
                await send(
                    ErrorEvent(
                        job_id=job_id,
                        error_code="INTERNAL_ERROR",
                        message=str(exc),
                        details={"type": type(exc).__name__},
                    )
                )

        writer_task = asyncio.create_task(writer())
        try:
            while True:
                raw_text = await websocket.receive_text()
                try:
                    payload = json.loads(raw_text)
                except json.JSONDecodeError:
                    continue
                if not isinstance(payload, dict):
                    continue
                task = asyncio.create_task(run_message(payload))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
        except WebSocketDisconnect:
            pass
        finally:
            writer_task.cancel()
            for task in tasks:
                task.cancel()
            hub.unregister(queue)

    # ------------------------------------------------------------------ http

    @app.get("/api/session")
    async def session_info(request: Request) -> JSONResponse:
        """Lets the SPA confirm its token before opening the socket."""
        require_token(request, policy)
        return JSONResponse({"ok": True, "storage": str(app.state.layout["root"])})

    # ------------------------------------------------------- browser capture

    # Used only when `capture_mode` reported "browser". The chunks arrive as
    # separate POSTs so a crashed tab leaves recoverable audio on disk rather
    # than an empty file.

    @app.post("/api/upload/start")
    async def upload_start(request: Request) -> JSONResponse:
        require_token(request, policy)
        body = await request.json()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        meeting_id = str(body.get("meeting_id") or stamp)
        session = app.state.uploads.start(meeting_id)
        hub: Hub = app.state.hub
        hub.broadcast({"type": "audio_event", "event": "state", "data": {"state": "recording"}})
        return JSONResponse({"session_id": session.session_id, "meeting_id": meeting_id})

    @app.post("/api/upload/chunk")
    async def upload_chunk(request: Request, session: str) -> JSONResponse:
        require_token(request, policy)
        chunk = await request.body()
        try:
            received = await app.state.uploads.append(session, chunk)
        except UploadError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return JSONResponse({"bytes_received": received})

    @app.post("/api/upload/finish")
    async def upload_finish(request: Request, session: str) -> JSONResponse:
        require_token(request, policy)
        hub: Hub = app.state.hub
        try:
            output, duration = await app.state.uploads.finish(session)
        except UploadError as exc:
            hub.broadcast(
                {
                    "type": "audio_event",
                    "event": "error",
                    "data": {"code": "UPLOAD_FAILED", "message": str(exc)},
                }
            )
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        # Same two events the native helper emits, so the Record view and the
        # overlay need no idea which recorder produced the file.
        hub.broadcast({"type": "audio_event", "event": "state", "data": {"state": "stopped"}})
        hub.broadcast(
            {
                "type": "audio_event",
                "event": "complete",
                "data": {"path": str(output), "durationSec": duration},
            }
        )
        return JSONResponse({"path": str(output), "durationSec": duration})

    @app.post("/api/upload/abort")
    async def upload_abort(request: Request, session: str) -> JSONResponse:
        require_token(request, policy)
        app.state.uploads.discard(session)
        return JSONResponse({"ok": True})

    @app.get("/media")
    async def media(request: Request, path: str) -> FileResponse:
        """Serve a recording to the in-page audio player.

        Replaces Tauri's `convertFileSrc` asset protocol.
        """
        require_token(request, policy)
        resolved = _resolve_under(app.state.layout["root"], path)
        if not resolved.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such recording")
        return FileResponse(resolved)

    if SPA_DIR.is_dir():
        # Not a StaticFiles mount: `html=True` serves index.html for directory
        # paths only, so reloading on a client-side route like /library 404s.
        # `frontend()` falls back for navigations and still 404s missing assets.
        app.frontend("/", directory=SPA_DIR)

    return app
