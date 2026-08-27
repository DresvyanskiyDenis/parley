"""Supervisor for the native audio-capture helper.

Replaces the Tauri/Rust `commands/audio_helper.rs` + `commands/recording.rs`
pair. The helper is an unchanged JSON-lines stdio process:

    in   {"cmd": "start", "args": {"outputPath": ..., "inputDeviceUID": ...}}
         {"cmd": "pause"} | {"cmd": "resume"} | {"cmd": "stop"}
         {"cmd": "status"} | {"cmd": "shutdown"}
    out  {"type": "state"|"level"|"complete"|"error"|"status", "ts": float,
          "data": {...}}

Events are forwarded verbatim to the browser over the WebSocket as
`audio:<type>`, which is exactly the envelope the React `lib/events.ts`
consumers already expect.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path
from typing import Any, Awaitable, Callable

from stenopad.bundle import resource_root

EventSink = Callable[[str, dict[str, Any]], Awaitable[None]]

# The helper prints one JSON object per line. A pathological line (a Swift
# crash dump, say) must not be buffered without bound.
_MAX_LINE_BYTES = 1 << 20


class AudioHelperError(RuntimeError):
    """The native helper could not be started or refused a command."""


def resolve_binary() -> Path:
    """Locate the capture helper.

    Order: explicit override, the copy shipped next to the repo, then PATH.
    Raises rather than silently degrading — a missing helper means the
    default capture path is gone, and the user needs to know that now.
    """
    override = os.environ.get("STENOPAD_AUDIO_BIN")
    if override:
        path = Path(override).expanduser()
        if not path.is_file():
            raise AudioHelperError(f"STENOPAD_AUDIO_BIN does not point at a file: {path}")
        return path

    bundled = resource_root() / "native" / "stenopad-audio-aarch64-apple-darwin"
    if bundled.is_file():
        return bundled

    found = shutil.which("stenopad-audio")
    if found:
        return Path(found)

    raise AudioHelperError(
        "Native audio helper not found. Build it with `make helper`, or set "
        "STENOPAD_AUDIO_BIN. Browser capture remains available as a fallback."
    )


async def list_input_devices(binary: Path | None = None) -> list[dict[str, Any]]:
    """One-shot `list-input-devices` subcommand — populates the mic picker."""
    exe = binary or resolve_binary()
    proc = await asyncio.create_subprocess_exec(
        str(exe),
        "list-input-devices",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    if proc.returncode != 0:
        raise AudioHelperError(
            f"list-input-devices exited {proc.returncode}: {stderr.decode(errors='replace').strip()}"
        )
    try:
        devices = json.loads(stdout.decode())
    except json.JSONDecodeError as exc:
        raise AudioHelperError(f"list-input-devices emitted non-JSON: {stdout!r}") from exc
    if not isinstance(devices, list):
        raise AudioHelperError(
            f"list-input-devices emitted {type(devices).__name__}, expected list"
        )
    return devices


class AudioHelper:
    """Owns one long-lived helper process and pumps its events to a sink."""

    def __init__(self, sink: EventSink, binary: Path | None = None) -> None:
        self._sink = sink
        self._binary = binary
        self._proc: asyncio.subprocess.Process | None = None
        self._reader: asyncio.Task[None] | None = None
        # Serialises start/stop against the reader's respawn path.
        self._lock = asyncio.Lock()

    @property
    def alive(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    async def _spawn(self) -> None:
        exe = self._binary or resolve_binary()
        self._proc = await asyncio.create_subprocess_exec(
            str(exe),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=_MAX_LINE_BYTES,
        )
        self._reader = asyncio.create_task(self._pump(), name="audio-helper-stdout")

    async def _pump(self) -> None:
        """Forward every helper event until the process closes stdout."""
        assert self._proc is not None and self._proc.stdout is not None
        stream = self._proc.stdout
        while True:
            try:
                line = await stream.readline()
            except (asyncio.LimitOverrunError, ValueError):
                # Oversized line: drop it, keep the stream usable.
                continue
            if not line:
                break
            text = line.decode(errors="replace").strip()
            if not text:
                continue
            try:
                event = json.loads(text)
            except json.JSONDecodeError:
                # The helper also logs human-readable lines to stdout on some
                # paths; those are not protocol violations, just noise.
                continue
            etype = event.get("type")
            if not isinstance(etype, str):
                continue
            data = event.get("data")
            await self._sink(etype, data if isinstance(data, dict) else {})

        # stdout closed => the helper is gone. Tell the UI rather than leaving
        # the Record view spinning on a dead process.
        await self._sink(
            "error",
            {
                "code": "HELPER_DIED",
                "message": "Audio helper exited unexpectedly.",
                "hint": "Recording was stopped. Press Record to restart the helper.",
            },
        )

    async def _send(self, payload: dict[str, Any]) -> None:
        if not self.alive or self._proc is None or self._proc.stdin is None:
            raise AudioHelperError("Audio helper is not running.")
        self._proc.stdin.write(json.dumps(payload).encode() + b"\n")
        await self._proc.stdin.drain()

    async def ensure_started(self) -> None:
        async with self._lock:
            if not self.alive:
                await self._spawn()

    async def start(self, output_path: Path, input_device_uid: str | None = None) -> None:
        """Begin capture. Respawns once if the helper died between recordings.

        `inputDeviceUID` is forwarded camelCase because the helper matches
        argument keys by exact string — the same contract the Rust shell had.
        """
        args: dict[str, Any] = {"outputPath": str(output_path)}
        if input_device_uid and input_device_uid != "default":
            args["inputDeviceUID"] = input_device_uid
        command = {"cmd": "start", "args": args}

        await self.ensure_started()
        try:
            await self._send(command)
        except AudioHelperError:
            async with self._lock:
                await self._teardown()
                await self._spawn()
            await self._send(command)

    async def pause(self) -> None:
        await self._send({"cmd": "pause"})

    async def resume(self) -> None:
        await self._send({"cmd": "resume"})

    async def stop(self) -> None:
        await self._send({"cmd": "stop"})

    async def _teardown(self) -> None:
        if self._reader is not None:
            self._reader.cancel()
            self._reader = None
        if self._proc is not None and self._proc.returncode is None:
            self._proc.kill()
            await self._proc.wait()
        self._proc = None

    async def shutdown(self) -> None:
        """Ask politely, then kill. Called from the FastAPI lifespan exit."""
        async with self._lock:
            if self.alive:
                try:
                    await self._send({"cmd": "shutdown"})
                    assert self._proc is not None
                    await asyncio.wait_for(self._proc.wait(), timeout=5.0)
                except (AudioHelperError, asyncio.TimeoutError):
                    pass
            await self._teardown()
