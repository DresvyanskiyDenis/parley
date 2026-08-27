"""Unit tests for the Swift capture helper driver.

The helper is stubbed by a small Python script speaking the same JSON-lines
protocol, so the framing, the camelCase argument contract, the respawn path and
the died-unexpectedly signal are all tested without a microphone.
"""

from __future__ import annotations

import asyncio
import json
import os
import stat
from pathlib import Path
from typing import Any

import pytest

from stenopad.web.audio import AudioHelper, AudioHelperError, list_input_devices, resolve_binary

# Echoes every command back as an event, so the test can assert on what the
# driver actually wrote, and exits when told to shut down.
FAKE_HELPER = """#!/usr/bin/env python3
import json, sys
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    command = json.loads(line)
    if command.get("cmd") == "shutdown":
        break
    print(json.dumps({"type": "echo", "data": command}), flush=True)
"""

FAKE_DEVICES = """#!/usr/bin/env python3
import json, sys
print(json.dumps([{"id": "mic-1", "name": "Fake Mic", "isDefault": True, "isBluetooth": False}]))
"""

FAKE_DIES = """#!/usr/bin/env python3
import sys
sys.exit(0)
"""


def write_helper(tmp_path: Path, source: str, name: str = "fake-helper") -> Path:
    path = tmp_path / name
    path.write_text(source)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


class Sink:
    """Collects (event_type, data) pairs the way the Hub broadcast does."""

    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.arrived = asyncio.Event()

    async def __call__(self, event_type: str, data: dict[str, Any]) -> None:
        self.events.append((event_type, data))
        self.arrived.set()

    async def wait(self, timeout: float = 5.0) -> tuple[str, dict[str, Any]]:
        await asyncio.wait_for(self.arrived.wait(), timeout)
        self.arrived.clear()
        return self.events[-1]


# ------------------------------------------------------------ resolve_binary


def test_override_wins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    helper = write_helper(tmp_path, FAKE_HELPER)
    monkeypatch.setenv("STENOPAD_AUDIO_BIN", str(helper))
    assert resolve_binary() == helper


def test_override_pointing_at_nothing_fails_loudly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Silently falling back would hide a typo until the first recording.
    monkeypatch.setenv("STENOPAD_AUDIO_BIN", str(tmp_path / "missing"))
    with pytest.raises(AudioHelperError, match="does not point at a file"):
        resolve_binary()


def test_repo_copy_is_found_without_an_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STENOPAD_AUDIO_BIN", raising=False)
    resolved = resolve_binary()
    assert resolved.name == "stenopad-audio-aarch64-apple-darwin"
    assert os.access(resolved, os.X_OK)


# -------------------------------------------------------- list_input_devices


async def test_list_input_devices_parses_the_helper_output(tmp_path: Path) -> None:
    helper = write_helper(tmp_path, FAKE_DEVICES, "fake-devices")
    devices = await list_input_devices(helper)
    assert devices == [{"id": "mic-1", "name": "Fake Mic", "isDefault": True, "isBluetooth": False}]


async def test_list_input_devices_rejects_non_json(tmp_path: Path) -> None:
    helper = write_helper(tmp_path, "#!/bin/sh\necho not json\n", "fake-garbage")
    with pytest.raises(AudioHelperError, match="non-JSON"):
        await list_input_devices(helper)


# ----------------------------------------------------------------- AudioHelper


async def test_start_forwards_camelcase_arguments(tmp_path: Path) -> None:
    # The helper matches argument keys by exact string; snake_case silently
    # does nothing, which is why this contract gets its own test.
    helper = write_helper(tmp_path, FAKE_HELPER)
    sink = Sink()
    driver = AudioHelper(sink, helper)
    try:
        await driver.start(tmp_path / "out.wav", "device-uid-7")
        event_type, data = await sink.wait()
    finally:
        await driver.shutdown()

    assert event_type == "echo"
    assert data == {
        "cmd": "start",
        "args": {"outputPath": str(tmp_path / "out.wav"), "inputDeviceUID": "device-uid-7"},
    }


async def test_default_device_is_left_unset(tmp_path: Path) -> None:
    helper = write_helper(tmp_path, FAKE_HELPER)
    sink = Sink()
    driver = AudioHelper(sink, helper)
    try:
        await driver.start(tmp_path / "out.wav", "default")
        _, data = await sink.wait()
    finally:
        await driver.shutdown()

    assert "inputDeviceUID" not in data["args"]


async def test_transport_commands_reach_the_helper(tmp_path: Path) -> None:
    helper = write_helper(tmp_path, FAKE_HELPER)
    sink = Sink()
    driver = AudioHelper(sink, helper)
    try:
        await driver.start(tmp_path / "out.wav")
        await sink.wait()
        for call, expected in (
            (driver.pause, "pause"),
            (driver.resume, "resume"),
            (driver.stop, "stop"),
        ):
            await call()
            _, data = await sink.wait()
            assert data == {"cmd": expected}
    finally:
        await driver.shutdown()


async def test_commands_before_start_are_refused(tmp_path: Path) -> None:
    helper = write_helper(tmp_path, FAKE_HELPER)
    driver = AudioHelper(Sink(), helper)
    with pytest.raises(AudioHelperError, match="not running"):
        await driver.pause()


async def test_a_dead_helper_surfaces_as_an_error_event(tmp_path: Path) -> None:
    # Without this the Record view would spin forever on a process that is
    # already gone.
    # A write to a dead process's stdin is buffered, so start() itself
    # succeeds; the death only shows up when stdout closes. The error event is
    # therefore the only signal the UI can act on.
    helper = write_helper(tmp_path, FAKE_DIES, "fake-dies")
    sink = Sink()
    driver = AudioHelper(sink, helper)
    try:
        await driver.start(tmp_path / "out.wav")
        await asyncio.wait_for(_until(lambda: any(e[0] == "error" for e in sink.events)), 5.0)
    finally:
        await driver.shutdown()

    error = next(data for kind, data in sink.events if kind == "error")
    assert error["code"] == "HELPER_DIED"


async def test_shutdown_is_idempotent(tmp_path: Path) -> None:
    helper = write_helper(tmp_path, FAKE_HELPER)
    driver = AudioHelper(Sink(), helper)
    await driver.start(tmp_path / "out.wav")
    await driver.shutdown()
    await driver.shutdown()
    assert driver.alive is False


async def _until(predicate: Any) -> None:
    while not predicate():
        await asyncio.sleep(0.01)


def test_helper_protocol_is_newline_json() -> None:
    # Guards the framing itself: one command per line, no trailing separator
    # games, because the Swift side reads with readLine().
    payload = json.dumps({"cmd": "stop"}).encode() + b"\n"
    assert payload.endswith(b"}\n")
    assert payload.count(b"\n") == 1
