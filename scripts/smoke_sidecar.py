#!/usr/bin/env python3
"""End-to-end smoke test for the bundled Python sidecar binary.

Mirrors Tauri's spawn behavior precisely so we catch the bugs that ship to
the user — including timing bugs like the bind/connect race that earlier
versions of this script missed.

Specifically:
- Same argv as Tauri: `<binary> sidecar --socket /tmp/<...>.sock`
- Same socket path style: /tmp/... (NOT a private TMPDIR like /var/folders/...)
- Reads stdout line-by-line in the foreground; connects the INSTANT READY
  appears (no polling delay) so a Python-side race between READY-print and
  socket-bind reproduces here, not on the user's machine.

Exits 0 on success, non-zero on any failure with stderr details.

Usage:
    python scripts/smoke_sidecar.py <path-to-binary> [--prefetch <kind>[,<kind>...]]

The optional --prefetch flag will actually call prefetch_model for each kind
(stt_whisper / stt_parakeet / diarization / ner). This downloads real models
(multi-GB) and exercises the full SSL + HF path — use locally, not on CI.
Without --prefetch the script only confirms imports succeed (cheap, 1-2 min).
"""

from __future__ import annotations

import json
import os
import select
import socket as socket_lib
import subprocess
import sys
import time
import uuid
from pathlib import Path

READY_TIMEOUT_S = 90  # PyInstaller cold-start
PING_TIMEOUT_S = 15
# probe_models imports the full ML stack incl. pyannote → matplotlib,
# which builds a font cache on first run (~30-60s). Give it 2 minutes.
PROBE_TIMEOUT_S = 180
# Real model download + first-load. Whisper-large is ~3 GB, pyannote ~250 MB
# but gated; give each kind its own generous ceiling.
PREFETCH_TIMEOUT_S = 900

VALID_PREFETCH_KINDS = ("stt_whisper", "stt_parakeet", "diarization", "ner")


def _request(
    sock: socket_lib.socket, payload: dict, expect_type: str, timeout_s: float = PING_TIMEOUT_S
) -> dict | None:
    """Send one JSON line, read newline-delimited responses, return the first
    one whose `type` matches `expect_type`. Returns None on timeout or mismatch.
    Mirrors what python_sidecar.rs does in the Rust client."""
    line = json.dumps(payload) + "\n"
    sock.sendall(line.encode("utf-8"))
    sock.settimeout(timeout_s)

    buf = b""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            chunk = sock.recv(65536)
        except socket_lib.timeout:
            print(
                f"[smoke] FAIL: timed out waiting for {expect_type} after {timeout_s}s",
                file=sys.stderr,
            )
            return None
        if not chunk:
            print(f"[smoke] FAIL: socket closed while waiting for {expect_type}", file=sys.stderr)
            return None
        buf += chunk
        while b"\n" in buf:
            head, _, buf = buf.partition(b"\n")
            try:
                msg = json.loads(head.decode("utf-8"))
            except json.JSONDecodeError as exc:
                print(f"[smoke] FAIL: non-JSON response: {exc}", file=sys.stderr)
                return None
            if msg.get("type") == expect_type:
                return msg
            if msg.get("type") == "error":
                print(f"[smoke] FAIL: sidecar error: {msg}", file=sys.stderr)
                return None
            # progress / token_stream / etc — keep reading
    print(f"[smoke] FAIL: timed out waiting for {expect_type}", file=sys.stderr)
    return None


def main() -> int:
    args = sys.argv[1:]
    if not args:
        print(
            "usage: smoke_sidecar.py <binary> [--prefetch kind[,kind...]]",
            file=sys.stderr,
        )
        return 2

    prefetch_kinds: list[str] = []
    if "--prefetch" in args:
        idx = args.index("--prefetch")
        try:
            raw = args[idx + 1]
        except IndexError:
            print("[smoke] FAIL: --prefetch requires a value", file=sys.stderr)
            return 2
        prefetch_kinds = [k.strip() for k in raw.split(",") if k.strip()]
        for k in prefetch_kinds:
            if k not in VALID_PREFETCH_KINDS:
                print(
                    f"[smoke] FAIL: unknown prefetch kind {k!r} "
                    f"(valid: {', '.join(VALID_PREFETCH_KINDS)})",
                    file=sys.stderr,
                )
                return 2
        # Strip the flag + value
        args = args[:idx] + args[idx + 2 :]

    if len(args) != 1:
        print(
            "usage: smoke_sidecar.py <binary> [--prefetch kind[,kind...]]",
            file=sys.stderr,
        )
        return 2

    binary = Path(args[0]).resolve()
    if not binary.exists():
        print(f"[smoke] FAIL: binary not found at {binary}", file=sys.stderr)
        return 1
    if not os.access(binary, os.X_OK):
        print(f"[smoke] FAIL: binary not executable: {binary}", file=sys.stderr)
        return 1

    print(f"[smoke] binary: {binary} ({binary.stat().st_size / 1_000_000:.1f} MB)")

    # /tmp matches what Tauri's Rust client passes — using TMPDIR would mask
    # any path-handling difference between dev and bundled execution.
    sock_path = f"/tmp/stenopad-smoke-{os.getpid()}-{uuid.uuid4().hex}.sock"
    Path(sock_path).unlink(missing_ok=True)

    proc = subprocess.Popen(
        [str(binary), "sidecar", "--socket", sock_path],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    stderr_buf = bytearray()
    deadline = time.monotonic() + READY_TIMEOUT_S
    ready_socket: str | None = None
    stdout_buf = bytearray()

    try:
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                # Drain remaining stderr for diagnostics
                if proc.stderr is not None:
                    stderr_buf.extend(proc.stderr.read() or b"")
                print(
                    f"[smoke] FAIL: sidecar exited (code {proc.returncode}) before READY",
                    file=sys.stderr,
                )
                print(
                    f"[smoke] sidecar stderr:\n{stderr_buf.decode('utf-8', 'replace')}",
                    file=sys.stderr,
                )
                return 1

            assert proc.stdout is not None
            assert proc.stderr is not None
            readable, _, _ = select.select([proc.stdout, proc.stderr], [], [], 0.05)
            for fd in readable:
                chunk = os.read(fd.fileno(), 4096)
                if not chunk:
                    continue
                if fd is proc.stdout:
                    stdout_buf.extend(chunk)
                    while b"\n" in stdout_buf:
                        line, _, rest = stdout_buf.partition(b"\n")
                        stdout_buf = bytearray(rest)
                        text = line.decode("utf-8", "replace").rstrip()
                        print(f"[sidecar out] {text}", file=sys.stderr, flush=True)
                        if text.startswith("READY socket="):
                            ready_socket = text.removeprefix("READY socket=").strip()
                else:
                    stderr_buf.extend(chunk)
                    sys.stderr.buffer.write(b"[sidecar err] " + chunk)
                    sys.stderr.flush()
            if ready_socket:
                break

        if not ready_socket:
            print(f"[smoke] FAIL: no READY after {READY_TIMEOUT_S}s", file=sys.stderr)
            return 1

        print(f"[smoke] READY at {ready_socket} — connecting immediately")

        # CONNECT IMMEDIATELY. No sleep. If there's a bind/connect race in the
        # sidecar, this will fail with ENOENT/ECONNREFUSED. That's the point.
        sock = socket_lib.socket(socket_lib.AF_UNIX, socket_lib.SOCK_STREAM)
        sock.settimeout(PING_TIMEOUT_S)
        try:
            sock.connect(ready_socket)
        except (FileNotFoundError, ConnectionRefusedError) as exc:
            print(
                f"[smoke] FAIL: connect raced bind: {exc}. "
                f"Sidecar printed READY before binding the socket.",
                file=sys.stderr,
            )
            return 1

        if not _request(sock, {"type": "ping", "request_id": "smoke-ping"}, "pong"):
            return 1
        print("[smoke] OK: pong received")

        # Probe ML imports inside the bundle. This is what catches
        # "X not installed" / "version.info not found" / native-extension
        # failures in the PyInstaller bundle BEFORE the user clicks Download.
        probe = _request(
            sock,
            {"type": "probe_models", "request_id": "smoke-probe"},
            "probe_models_result",
            timeout_s=PROBE_TIMEOUT_S,
        )
        if probe is None:
            return 1

        modules = probe.get("modules", {})
        failures = [(name, info["error"]) for name, info in modules.items() if not info.get("ok")]
        if failures:
            print("[smoke] FAIL: ML import probe found bundle issues:", file=sys.stderr)
            for name, err in failures:
                print(f"  - {name}: {err}", file=sys.stderr)
            return 1
        print(
            f"[smoke] OK: probe_models — {len(modules)} modules imported cleanly: "
            + ", ".join(sorted(modules.keys()))
        )

        # Optional: actually exercise the prefetch_model handlers. This is what
        # users hit when they click Download in the Settings page, so any
        # regression there must fail here. Multi-GB downloads — only run locally.
        if prefetch_kinds:
            for kind in prefetch_kinds:
                print(f"[smoke] prefetch_model: {kind} (this can take many minutes)")
                resp = _request(
                    sock,
                    {
                        "type": "prefetch_model",
                        "request_id": f"smoke-prefetch-{kind}",
                        "kind": kind,
                    },
                    "prefetch_model_result",
                    timeout_s=PREFETCH_TIMEOUT_S,
                )
                if resp is None:
                    return 1
                if not resp.get("ok"):
                    print(
                        f"[smoke] FAIL: prefetch_model {kind} returned ok=false: "
                        f"{resp.get('message')}",
                        file=sys.stderr,
                    )
                    return 1
                print(f"[smoke] OK: prefetch_model {kind}")
        return 0
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        Path(sock_path).unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
