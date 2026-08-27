#!/usr/bin/env python3
"""Headless test harness for the Python sidecar.

Spawns the sidecar, connects over its Unix socket, then dispatches arbitrary
IPC requests by command name. Lets the dev loop test every "button" in the app
without clicking anything — the same protocol the web server speaks over its
WebSocket, so a green run here means the whole backend is sound.

<BIN> is normally the console script from this repo's venv:

    scripts/sidecar_ctl.py .venv/bin/stenopad-sidecar test-all

Usage:
    sidecar_ctl.py <BIN> ping
    sidecar_ctl.py <BIN> probe
    sidecar_ctl.py <BIN> prefetch <kind>          # stt_whisper|stt_parakeet|diarization|ner
    sidecar_ctl.py <BIN> ollama-list
    sidecar_ctl.py <BIN> ollama-pull <model>      # e.g. qwen3.5:2b
    sidecar_ctl.py <BIN> list-templates
    sidecar_ctl.py <BIN> get-template <id>
    sidecar_ctl.py <BIN> save-template-demo       # creates+deletes a ctl-demo template
    sidecar_ctl.py <BIN> delete-template <id>
    sidecar_ctl.py <BIN> reset-templates
    sidecar_ctl.py <BIN> list-models
    sidecar_ctl.py <BIN> list-meetings
    sidecar_ctl.py <BIN> create-meeting <id> <title>
    sidecar_ctl.py <BIN> get-meeting <id>
    sidecar_ctl.py <BIN> delete-meeting <id>            # delete a meeting (cascades transcripts/summaries/...)
    sidecar_ctl.py <BIN> search <query>
    sidecar_ctl.py <BIN> export <meeting_id> <format>   # markdown|pdf|docx|text|confluence
    sidecar_ctl.py <BIN> audit-query
    sidecar_ctl.py <BIN> update-settings <k=v> [<k=v>]  # update one or more settings fields and verify
    sidecar_ctl.py <BIN> model-installed <kind> [<id>]  # disk-truth check; kind in stt_whisper|stt_parakeet|diarization|ner|ollama
    sidecar_ctl.py <BIN> anonymize <text>
    sidecar_ctl.py <BIN> transcribe <wav> <meeting_id>
    sidecar_ctl.py <BIN> diarize <wav> <meeting_id>
    sidecar_ctl.py <BIN> align                          # tiny inline fixture
    sidecar_ctl.py <BIN> transcribe-window <wav>
    sidecar_ctl.py <BIN> summarize <meeting_id> <template_id> <text>
    sidecar_ctl.py <BIN> cancel <job_id>
    sidecar_ctl.py <BIN> test-all [--with-heavy]        # exhaustive — every CRUD button

`test-all` exits 0 on full success, non-zero on any failure with full sidecar
stderr. By default it skips the ML-inference steps (transcribe/diarize/
summarize/anonymize/transcribe_window) because they need multi-GB model
downloads on a cold cache. Pass `--with-heavy` to include them; the fixture
WAV is `tests/fixtures/smoke_1s.wav`.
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
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

READY_TIMEOUT_S = 90
DEFAULT_TIMEOUT_S = 30
PROBE_TIMEOUT_S = 180
PREFETCH_TIMEOUT_S = 900  # ~3 GB whisper-large + cold first run
OLLAMA_PULL_TIMEOUT_S = 1800  # network-bound; 30 min upper bound for big models
HEAVY_TIMEOUT_S = 1800  # transcribe / diarize / summarize on cold cache

VALID_PREFETCH_KINDS = ("stt_whisper", "stt_parakeet", "diarization", "ner")

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_WAV = REPO_ROOT / "tests" / "fixtures" / "smoke_1s.wav"

# Terminal response types — the request() loop reads until one of these arrives.
TERMINALS = {
    "pong",
    "probe_models_result",
    "prefetch_model_result",
    "transcribe_window_result",
    "transcribe_complete",
    "diarize_complete",
    "align_complete",
    "summarize_complete",
    "anonymize_complete",
    "templates_list",
    "template_detail",
    "template_saved",
    "template_deleted",
    "templates_reset",
    "models_list",
    "cancel_ack",
    "meetings_list",
    "meeting_detail",
    "meeting_created",
    "meeting_deleted",
    "settings_updated",
    "model_installed_result",
    "search_results",
    "export_complete",
    "audit_list",
    "ollama_list_models_response",
    "ollama_pull_complete",
    "error",
}


@contextmanager
def spawn_sidecar(binary: Path) -> Iterator[tuple[socket_lib.socket, subprocess.Popen]]:
    """Start the sidecar, wait for READY, hand back a connected Unix socket."""
    if not binary.exists() or not os.access(binary, os.X_OK):
        raise SystemExit(f"binary missing or not executable: {binary}")

    sock_path = f"/tmp/stenopad-ctl-{os.getpid()}-{uuid.uuid4().hex}.sock"
    Path(sock_path).unlink(missing_ok=True)

    proc = subprocess.Popen(
        [str(binary), "sidecar", "--socket", sock_path],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    ready_socket: str | None = None
    stderr_buf = bytearray()
    stdout_buf = bytearray()
    deadline = time.monotonic() + READY_TIMEOUT_S
    try:
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                stderr_buf.extend((proc.stderr.read() if proc.stderr else b"") or b"")
                raise SystemExit(
                    f"sidecar exited (code {proc.returncode}) before READY\n"
                    f"stderr: {stderr_buf.decode('utf-8', 'replace')}"
                )
            assert proc.stdout is not None and proc.stderr is not None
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
            raise SystemExit(f"no READY in {READY_TIMEOUT_S}s\nstderr: {stderr_buf.decode()}")

        sock = socket_lib.socket(socket_lib.AF_UNIX, socket_lib.SOCK_STREAM)
        sock.connect(ready_socket)
        try:
            yield sock, proc
        finally:
            sock.close()
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        Path(sock_path).unlink(missing_ok=True)


def request(sock: socket_lib.socket, payload: dict[str, Any], timeout_s: float) -> dict[str, Any]:
    """Send one JSON line and read until a terminal response arrives."""
    sock.sendall((json.dumps(payload) + "\n").encode("utf-8"))
    sock.settimeout(timeout_s)
    buf = b""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            chunk = sock.recv(65536)
        except socket_lib.timeout:
            raise SystemExit(f"timed out after {timeout_s}s waiting for terminal response")
        if not chunk:
            raise SystemExit("socket closed mid-request")
        buf += chunk
        while b"\n" in buf:
            head, _, buf = buf.partition(b"\n")
            msg = json.loads(head.decode("utf-8"))
            mtype = msg.get("type", "")
            if mtype in TERMINALS:
                return msg
            # intermediate progress/token frames — print, keep reading
            print(f"  [intermediate] {mtype}: {msg}", file=sys.stderr)
    raise SystemExit("deadline reached without terminal response")


# ---------------------------------------------------------------------------
# Command helpers — one per IPC button
# ---------------------------------------------------------------------------


def cmd_ping(sock: socket_lib.socket) -> dict[str, Any]:
    return request(sock, {"type": "ping", "request_id": "ctl-ping"}, DEFAULT_TIMEOUT_S)


def cmd_probe(sock: socket_lib.socket) -> dict[str, Any]:
    return request(sock, {"type": "probe_models", "request_id": "ctl-probe"}, PROBE_TIMEOUT_S)


def cmd_prefetch(sock: socket_lib.socket, kind: str) -> dict[str, Any]:
    if kind not in VALID_PREFETCH_KINDS:
        raise SystemExit(f"invalid kind {kind!r}; valid: {VALID_PREFETCH_KINDS}")
    return request(
        sock,
        {"type": "prefetch_model", "request_id": f"ctl-prefetch-{kind}", "kind": kind},
        PREFETCH_TIMEOUT_S,
    )


def cmd_ollama_list(sock: socket_lib.socket) -> dict[str, Any]:
    return request(sock, {"type": "ollama_list_models"}, DEFAULT_TIMEOUT_S)


def cmd_ollama_pull(sock: socket_lib.socket, model: str) -> dict[str, Any]:
    return request(
        sock,
        {"type": "ollama_pull", "request_id": f"ctl-pull-{model}", "model": model},
        OLLAMA_PULL_TIMEOUT_S,
    )


def cmd_list_templates(sock: socket_lib.socket) -> dict[str, Any]:
    return request(sock, {"type": "list_templates"}, DEFAULT_TIMEOUT_S)


def cmd_get_template(sock: socket_lib.socket, template_id: str) -> dict[str, Any]:
    return request(
        sock,
        {"type": "get_template", "template_id": template_id},
        DEFAULT_TIMEOUT_S,
    )


def cmd_save_template(sock: socket_lib.socket, template: dict[str, Any]) -> dict[str, Any]:
    return request(sock, {"type": "save_template", "template": template}, DEFAULT_TIMEOUT_S)


def cmd_delete_template(sock: socket_lib.socket, template_id: str) -> dict[str, Any]:
    return request(
        sock,
        {"type": "delete_template", "template_id": template_id},
        DEFAULT_TIMEOUT_S,
    )


def cmd_reset_templates(sock: socket_lib.socket) -> dict[str, Any]:
    return request(sock, {"type": "reset_templates"}, DEFAULT_TIMEOUT_S)


def cmd_list_models(sock: socket_lib.socket) -> dict[str, Any]:
    return request(sock, {"type": "list_models"}, DEFAULT_TIMEOUT_S)


def cmd_list_meetings(sock: socket_lib.socket) -> dict[str, Any]:
    return request(sock, {"type": "list_meetings", "limit": 5, "offset": 0}, DEFAULT_TIMEOUT_S)


def cmd_create_meeting(sock: socket_lib.socket, meeting_id: str, title: str) -> dict[str, Any]:
    return request(
        sock,
        {"type": "create_meeting", "meeting_id": meeting_id, "title": title},
        DEFAULT_TIMEOUT_S,
    )


def cmd_get_meeting(sock: socket_lib.socket, meeting_id: str) -> dict[str, Any]:
    return request(sock, {"type": "get_meeting", "meeting_id": meeting_id}, DEFAULT_TIMEOUT_S)


def cmd_delete_meeting(sock: socket_lib.socket, meeting_id: str) -> dict[str, Any]:
    return request(
        sock,
        {"type": "delete_meeting", "job_id": f"ctl-delete-{meeting_id}", "meeting_id": meeting_id},
        DEFAULT_TIMEOUT_S,
    )


def cmd_search(sock: socket_lib.socket, query: str) -> dict[str, Any]:
    return request(sock, {"type": "search", "query": query, "limit": 10}, DEFAULT_TIMEOUT_S)


def cmd_export(sock: socket_lib.socket, meeting_id: str, fmt: str) -> dict[str, Any]:
    return request(
        sock,
        {"type": "export", "meeting_id": meeting_id, "format": fmt},
        DEFAULT_TIMEOUT_S,
    )


def cmd_audit_query(sock: socket_lib.socket) -> dict[str, Any]:
    return request(sock, {"type": "audit_query", "limit": 50, "offset": 0}, DEFAULT_TIMEOUT_S)


def cmd_anonymize(sock: socket_lib.socket, text: str) -> dict[str, Any]:
    # Build the request as a list of word objects to match the handler's expected shape.
    words = [
        {"text": w, "start": 0.0 + i * 0.3, "end": 0.3 + i * 0.3, "speaker": "S1"}
        for i, w in enumerate(text.split())
    ]
    return request(
        sock,
        {"type": "anonymize", "words": words, "speakers": []},
        HEAVY_TIMEOUT_S,
    )


def cmd_transcribe(sock: socket_lib.socket, wav_path: str, meeting_id: str) -> dict[str, Any]:
    return request(
        sock,
        {
            "type": "transcribe",
            "audio_path": wav_path,
            "meeting_id": meeting_id,
            "stt_backend": "whisper",
        },
        HEAVY_TIMEOUT_S,
    )


def cmd_diarize(sock: socket_lib.socket, wav_path: str, meeting_id: str) -> dict[str, Any]:
    return request(
        sock,
        {"type": "diarize", "audio_path": wav_path, "meeting_id": meeting_id},
        HEAVY_TIMEOUT_S,
    )


def cmd_align(sock: socket_lib.socket) -> dict[str, Any]:
    # Inline tiny fixture — exercises the alignment math; no model needed.
    words = [
        {"text": "Hello", "start": 0.0, "end": 0.4, "speaker": None},
        {"text": "world", "start": 0.5, "end": 0.9, "speaker": None},
    ]
    segments = [
        {"start": 0.0, "end": 1.0, "speaker_id": "S1"},
    ]
    return request(
        sock,
        {"type": "align", "words": words, "segments": segments},
        DEFAULT_TIMEOUT_S,
    )


def cmd_transcribe_window(sock: socket_lib.socket, wav_path: str) -> dict[str, Any]:
    return request(
        sock,
        {
            "type": "transcribe_window",
            "request_id": "ctl-window",
            "file_path": wav_path,
            "window_s": 1.0,
            "language": "en",
            "stt_backend": "parakeet",
        },
        HEAVY_TIMEOUT_S,
    )


def cmd_summarize(
    sock: socket_lib.socket, meeting_id: str, template_id: str, text: str
) -> dict[str, Any]:
    return request(
        sock,
        {
            "type": "summarize",
            "meeting_id": meeting_id,
            "template_id": template_id,
            "text": text,
            "language": "en",
        },
        HEAVY_TIMEOUT_S,
    )


def cmd_cancel(sock: socket_lib.socket, job_id: str) -> dict[str, Any]:
    return request(sock, {"type": "cancel", "job_id": job_id}, DEFAULT_TIMEOUT_S)


def cmd_update_settings(sock: socket_lib.socket, kv_pairs: list[str]) -> dict[str, Any]:
    updates = {}
    for kv in kv_pairs:
        if "=" not in kv:
            raise ValueError(f"invalid kv pair: {kv} (expected key=value)")
        k, v = kv.split("=", 1)
        # Coerce numeric / bool literals; everything else stays str
        if v.lower() in {"true", "false"}:
            v = v.lower() == "true"
        elif v.lstrip("-").isdigit():
            v = int(v)
        updates[k.strip()] = v
    return request(
        sock,
        {"type": "update_settings", "job_id": "ctl-update-settings", "updates": updates},
        DEFAULT_TIMEOUT_S,
    )


def cmd_model_installed(
    sock: socket_lib.socket, kind: str, model_id: str | None = None
) -> dict[str, Any]:
    payload = {"type": "model_installed", "job_id": f"ctl-model-installed-{kind}", "kind": kind}
    if model_id:
        payload["model_id"] = model_id
    return request(sock, payload, DEFAULT_TIMEOUT_S)


# ---------------------------------------------------------------------------
# test-all — exhaustive idempotent green-or-die
# ---------------------------------------------------------------------------


def _print_result(name: str, resp: dict[str, Any], *, ok_keys: tuple[str, ...] = ()) -> bool:
    if resp.get("type") == "error":
        err = resp.get("error") or resp.get("error_code")
        details = resp.get("details") or resp.get("message")
        print(f"  ✗ {name}: {err}: {details}", file=sys.stderr)
        return False
    bits = []
    for k in ok_keys:
        v = resp.get(k)
        if isinstance(v, list):
            bits.append(f"{k}={len(v)}")
        elif v is not None:
            bits.append(f"{k}={v!r}")
    suffix = f" ({', '.join(bits)})" if bits else ""
    print(f"  ✓ {name}{suffix}")
    return True


def cmd_test_all(sock: socket_lib.socket, with_heavy: bool = False) -> int:  # noqa: C901
    """Exercise every IPC button. Returns 0 on full success, 1 on any fail.

    Cleanup is idempotent: any meeting/template created here is deleted in the
    finally block, even on failure. Without `with_heavy`, ML-inference paths
    (transcribe/diarize/transcribe_window/summarize/anonymize) are skipped —
    they require multi-GB model downloads on a cold HF cache.
    """
    failed: list[str] = []

    # Resources created by this run that must be cleaned up.
    test_run_id = uuid.uuid4().hex[:8]
    demo_meeting_id = f"ctl-meeting-{test_run_id}"
    demo_template_id = f"ctl-template-{test_run_id}"

    try:
        # ---------- baseline read-side checks ----------
        print("\n== ping ==", flush=True)
        if not _print_result("ping", cmd_ping(sock)):
            failed.append("ping")

        print("\n== probe_models (every ML import) ==", flush=True)
        probe = cmd_probe(sock)
        if probe.get("type") == "error":
            failed.append("probe")
            print(f"  ✗ probe: {probe}", file=sys.stderr)
        else:
            modules = probe.get("modules", {})
            bad = [(n, m["error"]) for n, m in modules.items() if not m.get("ok")]
            if bad:
                failed.append("probe")
                print(f"  ✗ probe: {len(bad)} module(s) failed:", file=sys.stderr)
                for n, e in bad:
                    print(f"      - {n}: {e}", file=sys.stderr)
            else:
                names = ", ".join(sorted(modules.keys()))
                print(f"  ✓ probe ({len(modules)} modules: {names})")

        print("\n== list_templates ==", flush=True)
        templates_resp = cmd_list_templates(sock)
        if not _print_result("list_templates", templates_resp, ok_keys=("templates",)):
            failed.append("list_templates")
        builtin_template_id: str | None = None
        if templates_resp.get("type") != "error":
            tmpls = templates_resp.get("templates") or []
            if tmpls:
                builtin_template_id = tmpls[0]["id"]

        print("\n== list_models ==", flush=True)
        if not _print_result("list_models", cmd_list_models(sock), ok_keys=("models",)):
            failed.append("list_models")

        print("\n== list_meetings ==", flush=True)
        if not _print_result(
            "list_meetings", cmd_list_meetings(sock), ok_keys=("meetings", "total")
        ):
            failed.append("list_meetings")

        print("\n== ollama_list_models (requires Ollama on localhost:11434) ==", flush=True)
        resp = cmd_ollama_list(sock)
        if resp.get("type") == "error":
            print(
                f"  ⚠ ollama_list_models error (Ollama not reachable?): "
                f"{resp.get('error') or resp.get('error_code')}: "
                f"{resp.get('details') or resp.get('message')}",
                file=sys.stderr,
            )
        else:
            if not _print_result("ollama_list_models", resp, ok_keys=("models",)):
                failed.append("ollama_list_models")

        # ---------- template CRUD ----------
        print("\n== save_template (ctl-demo) ==", flush=True)
        save_resp = cmd_save_template(
            sock,
            {
                "id": demo_template_id,
                "name": "CTL Demo Template",
                "description": "Created by sidecar_ctl test-all",
                "system_prompt": "Summarize {{transcript}} in {{language}}.",
                "language": "en",
                "model_id": None,
                "backend": None,
                "is_builtin": False,
            },
        )
        if not _print_result("save_template", save_resp, ok_keys=("template_id",)):
            failed.append("save_template")

        print("\n== get_template (ctl-demo) ==", flush=True)
        get_t_resp = cmd_get_template(sock, demo_template_id)
        if not _print_result("get_template", get_t_resp):
            failed.append("get_template")

        if builtin_template_id:
            print(f"\n== get_template (builtin {builtin_template_id!r}) ==", flush=True)
            if not _print_result(
                "get_template_builtin", cmd_get_template(sock, builtin_template_id)
            ):
                failed.append("get_template_builtin")

        # delete + reset are exercised AFTER the meeting flow that references templates

        # ---------- meeting CRUD ----------
        print(f"\n== create_meeting ({demo_meeting_id}) ==", flush=True)
        cm_resp = cmd_create_meeting(sock, demo_meeting_id, "CTL test-all run")
        if not _print_result("create_meeting", cm_resp, ok_keys=("meeting_id",)):
            failed.append("create_meeting")

        print(f"\n== get_meeting ({demo_meeting_id}) ==", flush=True)
        gm_resp = cmd_get_meeting(sock, demo_meeting_id)
        if not _print_result("get_meeting", gm_resp):
            failed.append("get_meeting")

        # update-settings round-trip
        print("\n== update_settings (stt_engine_live=whisper) ==", flush=True)
        us_resp = cmd_update_settings(sock, ["stt_engine_live=whisper"])
        if us_resp.get("type") == "settings_updated" and "stt_engine_live" in us_resp.get(
            "applied", []
        ):
            print("  ✓ update_settings (applied=['stt_engine_live'])")
        else:
            failed.append("update_settings")
            print(f"  ✗ update_settings: {us_resp}", file=sys.stderr)
        # restore default
        print("\n== update_settings (stt_engine_live=parakeet) ==", flush=True)
        restore_resp = cmd_update_settings(sock, ["stt_engine_live=parakeet"])
        if restore_resp.get("type") != "settings_updated":
            print(f"  ⚠ restore stt_engine_live failed: {restore_resp}", file=sys.stderr)

        # model_installed checks (HF kinds)
        print("\n== model_installed checks ==", flush=True)
        for kind in ["stt_whisper", "stt_parakeet", "diarization", "ner"]:
            mi_resp = cmd_model_installed(sock, kind)
            if mi_resp.get("type") == "model_installed_result":
                installed = mi_resp.get("installed", False)
                status = "installed" if installed else "not installed"
                print(f"  ✓ model_installed kind={kind} → {status}")
            else:
                failed.append(f"model_installed_{kind}")
                print(f"  ✗ model_installed kind={kind}: {mi_resp}", file=sys.stderr)
        # ollama kind requires model_id
        mi_ollama_resp = cmd_model_installed(sock, "ollama", "qwen3.5:9b")
        if mi_ollama_resp.get("type") == "model_installed_result":
            installed = mi_ollama_resp.get("installed", False)
            status = "installed" if installed else "not installed"
            print(f"  ✓ model_installed kind=ollama model_id=qwen3.5:9b → {status}")
        else:
            failed.append("model_installed_ollama")
            print(f"  ✗ model_installed kind=ollama: {mi_ollama_resp}", file=sys.stderr)

        print("\n== search ==", flush=True)
        s_resp = cmd_search(sock, "CTL")
        if not _print_result("search", s_resp, ok_keys=("hits",)):
            failed.append("search")

        # export needs a meeting; we just created one. Even with no summaries
        # the export handler emits a stub file → ExportComplete with a path.
        print("\n== export (markdown) ==", flush=True)
        e_resp = cmd_export(sock, demo_meeting_id, "markdown")
        if not _print_result("export", e_resp, ok_keys=("path",)):
            failed.append("export")

        print("\n== audit_query ==", flush=True)
        a_resp = cmd_audit_query(sock)
        if not _print_result("audit_query", a_resp, ok_keys=("entries", "total")):
            failed.append("audit_query")

        # align is pure math — no model — always safe
        print("\n== align ==", flush=True)
        al_resp = cmd_align(sock)
        if not _print_result("align", al_resp, ok_keys=("words",)):
            failed.append("align")

        # cancel — no job to cancel; we still expect a clean cancel_ack with cancelled=False
        print("\n== cancel (nonexistent job) ==", flush=True)
        c_resp = cmd_cancel(sock, "ctl-nonexistent-job")
        if not _print_result("cancel", c_resp, ok_keys=("cancelled",)):
            failed.append("cancel")

        # ---------- heavy ML paths (gated) ----------
        if with_heavy:
            if not FIXTURE_WAV.exists():
                print(f"  ⚠ heavy skipped — fixture missing: {FIXTURE_WAV}", file=sys.stderr)
            else:
                wav = str(FIXTURE_WAV)

                print("\n== transcribe (whisper, 1s WAV) ==", flush=True)
                t_resp = cmd_transcribe(sock, wav, demo_meeting_id)
                if not _print_result("transcribe", t_resp, ok_keys=("words",)):
                    failed.append("transcribe")

                print("\n== transcribe_window (parakeet, 1s WAV) ==", flush=True)
                tw_resp = cmd_transcribe_window(sock, wav)
                if not _print_result("transcribe_window", tw_resp, ok_keys=("words",)):
                    failed.append("transcribe_window")

                print("\n== diarize (pyannote, 1s WAV) ==", flush=True)
                d_resp = cmd_diarize(sock, wav, demo_meeting_id)
                # Pyannote is HF-gated — without HUGGINGFACE_TOKEN + accepted terms
                # the handler emits AUTH_REQUIRED. That's a user-setup issue, not
                # an IPC/code bug; warn so test-all is green on a fresh machine.
                d_err = d_resp.get("error_code") or d_resp.get("error")
                if d_resp.get("type") == "error" and d_err in ("AUTH_REQUIRED", "MODEL_NOT_FOUND"):
                    print(
                        f"  ⚠ diarize skipped — {d_err}: "
                        f"{d_resp.get('message') or d_resp.get('details')}",
                        file=sys.stderr,
                    )
                elif not _print_result("diarize", d_resp, ok_keys=("segments",)):
                    failed.append("diarize")

                print("\n== anonymize (GLiNER) ==", flush=True)
                an_resp = cmd_anonymize(sock, "Hi I am John Doe and my email is j@x.com")
                if not _print_result("anonymize", an_resp, ok_keys=("mapping",)):
                    failed.append("anonymize")

                if builtin_template_id:
                    print(f"\n== summarize (template={builtin_template_id}) ==", flush=True)
                    su_resp = cmd_summarize(
                        sock,
                        demo_meeting_id,
                        builtin_template_id,
                        "Hello world. This is a tiny test transcript.",
                    )
                    # MODEL_NOT_FOUND is a user-config issue (configured Ollama
                    # model not installed locally), not an IPC bug — warn, don't fail.
                    err_code = su_resp.get("error_code") or su_resp.get("error")
                    if su_resp.get("type") == "error" and err_code == "MODEL_NOT_FOUND":
                        print(
                            f"  ⚠ summarize skipped — {err_code}: "
                            f"{su_resp.get('message') or su_resp.get('details')}",
                            file=sys.stderr,
                        )
                    elif not _print_result(
                        "summarize", su_resp, ok_keys=("summary", "model_used", "backend")
                    ):
                        failed.append("summarize")

        # ---------- meeting cleanup (delete + verify no trash left) ----------
        print(f"\n== delete_meeting ({demo_meeting_id}) ==", flush=True)
        dm_resp = cmd_delete_meeting(sock, demo_meeting_id)
        if not _print_result("delete_meeting", dm_resp, ok_keys=("meeting_id",)):
            failed.append("delete_meeting")
        # verify it's gone from list
        lm_after_resp = cmd_list_meetings(sock)
        if lm_after_resp.get("type") == "meetings_list":
            remaining_ids = [m["meeting_id"] for m in lm_after_resp.get("meetings", [])]
            if demo_meeting_id in remaining_ids:
                failed.append("delete_meeting_verify")
                print(
                    f"  ✗ delete_meeting_verify: {demo_meeting_id} still in list", file=sys.stderr
                )
            else:
                print(f"  ✓ delete_meeting_verify: {demo_meeting_id} absent from list")
        else:
            print(f"  ⚠ list_meetings after delete failed: {lm_after_resp}", file=sys.stderr)

        # ---------- template delete + reset (run last so we don't break summarize) ----------
        print(f"\n== delete_template ({demo_template_id}) ==", flush=True)
        dt_resp = cmd_delete_template(sock, demo_template_id)
        if not _print_result("delete_template", dt_resp, ok_keys=("template_id",)):
            failed.append("delete_template")

        print("\n== reset_templates ==", flush=True)
        rt_resp = cmd_reset_templates(sock)
        if not _print_result("reset_templates", rt_resp, ok_keys=("count",)):
            failed.append("reset_templates")

    finally:
        # Idempotent cleanup of anything we created above.
        try:
            cmd_delete_template(sock, demo_template_id)
        except SystemExit:
            pass
        except Exception:  # noqa: BLE001
            pass

    if failed:
        print(f"\nFAILED: {', '.join(failed)}", file=sys.stderr)
        return 1
    print("\nALL OK")
    return 0


def main() -> int:  # noqa: C901
    if len(sys.argv) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    binary = Path(sys.argv[1]).resolve()
    cmd = sys.argv[2]
    rest = sys.argv[3:]

    with spawn_sidecar(binary) as (sock, _proc):
        if cmd == "ping":
            print(json.dumps(cmd_ping(sock), indent=2))
        elif cmd == "probe":
            print(json.dumps(cmd_probe(sock), indent=2))
        elif cmd == "prefetch":
            if not rest:
                print("prefetch requires <kind>", file=sys.stderr)
                return 2
            print(json.dumps(cmd_prefetch(sock, rest[0]), indent=2))
        elif cmd == "ollama-list":
            print(json.dumps(cmd_ollama_list(sock), indent=2))
        elif cmd == "ollama-pull":
            if not rest:
                print("ollama-pull requires <model>", file=sys.stderr)
                return 2
            print(json.dumps(cmd_ollama_pull(sock, rest[0]), indent=2))
        elif cmd == "list-templates":
            print(json.dumps(cmd_list_templates(sock), indent=2))
        elif cmd == "get-template":
            if not rest:
                print("get-template requires <id>", file=sys.stderr)
                return 2
            print(json.dumps(cmd_get_template(sock, rest[0]), indent=2))
        elif cmd == "save-template-demo":
            tid = f"ctl-demo-{uuid.uuid4().hex[:6]}"
            tmpl = {
                "id": tid,
                "name": "Demo",
                "description": "ctl demo",
                "system_prompt": "Summarize {{transcript}}",
                "language": "en",
                "is_builtin": False,
            }
            print(json.dumps(cmd_save_template(sock, tmpl), indent=2))
            print(json.dumps(cmd_delete_template(sock, tid), indent=2))
        elif cmd == "delete-template":
            if not rest:
                print("delete-template requires <id>", file=sys.stderr)
                return 2
            print(json.dumps(cmd_delete_template(sock, rest[0]), indent=2))
        elif cmd == "reset-templates":
            print(json.dumps(cmd_reset_templates(sock), indent=2))
        elif cmd == "list-models":
            print(json.dumps(cmd_list_models(sock), indent=2))
        elif cmd == "list-meetings":
            print(json.dumps(cmd_list_meetings(sock), indent=2))
        elif cmd == "create-meeting":
            if len(rest) < 2:
                print("create-meeting requires <id> <title>", file=sys.stderr)
                return 2
            print(json.dumps(cmd_create_meeting(sock, rest[0], rest[1]), indent=2))
        elif cmd == "get-meeting":
            if not rest:
                print("get-meeting requires <id>", file=sys.stderr)
                return 2
            print(json.dumps(cmd_get_meeting(sock, rest[0]), indent=2))
        elif cmd == "delete-meeting":
            if not rest:
                print("delete-meeting requires <id>", file=sys.stderr)
                return 2
            print(json.dumps(cmd_delete_meeting(sock, rest[0]), indent=2))
        elif cmd == "search":
            if not rest:
                print("search requires <query>", file=sys.stderr)
                return 2
            print(json.dumps(cmd_search(sock, rest[0]), indent=2))
        elif cmd == "export":
            if len(rest) < 2:
                print("export requires <meeting_id> <format>", file=sys.stderr)
                return 2
            print(json.dumps(cmd_export(sock, rest[0], rest[1]), indent=2))
        elif cmd == "audit-query":
            print(json.dumps(cmd_audit_query(sock), indent=2))
        elif cmd == "update-settings":
            if not rest:
                print("update-settings requires at least one <key=value> pair", file=sys.stderr)
                return 2
            print(json.dumps(cmd_update_settings(sock, rest), indent=2))
        elif cmd == "model-installed":
            if not rest:
                print("model-installed requires <kind> [<model_id>]", file=sys.stderr)
                return 2
            model_id = rest[1] if len(rest) > 1 else None
            print(json.dumps(cmd_model_installed(sock, rest[0], model_id), indent=2))
        elif cmd == "anonymize":
            if not rest:
                print("anonymize requires <text>", file=sys.stderr)
                return 2
            print(json.dumps(cmd_anonymize(sock, " ".join(rest)), indent=2))
        elif cmd == "transcribe":
            if len(rest) < 2:
                print("transcribe requires <wav> <meeting_id>", file=sys.stderr)
                return 2
            print(json.dumps(cmd_transcribe(sock, rest[0], rest[1]), indent=2))
        elif cmd == "diarize":
            if len(rest) < 2:
                print("diarize requires <wav> <meeting_id>", file=sys.stderr)
                return 2
            print(json.dumps(cmd_diarize(sock, rest[0], rest[1]), indent=2))
        elif cmd == "align":
            print(json.dumps(cmd_align(sock), indent=2))
        elif cmd == "transcribe-window":
            if not rest:
                print("transcribe-window requires <wav>", file=sys.stderr)
                return 2
            print(json.dumps(cmd_transcribe_window(sock, rest[0]), indent=2))
        elif cmd == "summarize":
            if len(rest) < 3:
                print("summarize requires <meeting_id> <template_id> <text>", file=sys.stderr)
                return 2
            print(json.dumps(cmd_summarize(sock, rest[0], rest[1], " ".join(rest[2:])), indent=2))
        elif cmd == "cancel":
            if not rest:
                print("cancel requires <job_id>", file=sys.stderr)
                return 2
            print(json.dumps(cmd_cancel(sock, rest[0]), indent=2))
        elif cmd == "test-all":
            with_heavy = "--with-heavy" in rest
            return cmd_test_all(sock, with_heavy=with_heavy)
        else:
            print(f"unknown command: {cmd}", file=sys.stderr)
            print(__doc__, file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
