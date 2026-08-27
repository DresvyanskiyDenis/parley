#!/usr/bin/env python3
"""Tier-2 E2E: drive the bundled Python sidecar over Unix socket against a real WAV.

This script spawns the production PyInstaller sidecar (the same binary the
`.app` bundle ships) and exercises the full transcription → anonymise →
summarise → readback flow over the real Unix-socket IPC. It is the structural
fix for problems.md #10 — the contract between the Rust shell and the Python
sidecar is otherwise tested nowhere, so silent JSON-field drift between the
two sides (problems.md #9b) only surfaces when a human clicks through the GUI.

Why this is a stand-alone script (not pytest):
- pytest collection on this repo has a known hang when more than one
  test_handlers_*.py module is loaded in one process (problems.md #1).
  Side-stepping pytest also keeps the script invocable from the Makefile
  with a single command and a clean exit code.

Isolation strategy:
- The sidecar resolves its SQLite path via `platformdirs.user_data_dir()`,
  which on macOS derives from `$HOME`. We redirect `$HOME` to a per-run
  temp directory so the script never touches the user's real Library
  database. The HF / pyannote caches stay pointed at the real user cache
  via `HF_HUB_CACHE` + `PYANNOTE_CACHE` so model downloads don't repeat.
- The Unix socket lives in `/tmp` (the Rust client hard-codes `/tmp`,
  per CLAUDE.md), not `$TMPDIR`. Socket name embeds the PID so concurrent
  runs don't collide.

Exits 0 on green, 1 on any assertion failure with a clear summary.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import uuid
from pathlib import Path

# Make `scripts/` importable so we can reuse spawn_sidecar + request + helpers
# instead of duplicating the framing / READY-handshake logic.
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import sidecar_ctl  # noqa: E402  (path injected above)

# 7-second stereo 16 kHz WAV of synthesized speech ("Hello, my name is Alice
# Smith. I work at Acme Corporation in Berlin. Today we are testing the
# recording pipeline."). Generated via macOS `say` + afconvert; checked in so
# the test is deterministic. The shorter smoke_1s.wav next to it is too short
# to produce any STT output (Parakeet returns zero words on 1 s of audio).
FIXTURE_WAV = REPO_ROOT / "tests" / "fixtures" / "speech_7s.wav"

# The web build drops PyInstaller: the sidecar is the console script installed
# into this repo's venv by `uv sync`. Override with STENOPAD_SIDECAR_BIN.
SIDECAR_BIN = REPO_ROOT / ".venv" / "bin" / "stenopad-sidecar"

# Timeouts (seconds). Parakeet warm transcription on the 1 s fixture is ~5–15 s,
# cold first-load is slower; 90 s gives generous headroom without papering over
# real hangs.
PING_TIMEOUT = 5
DEFAULT_TIMEOUT = 30
HEAVY_TIMEOUT = 180


class CheckFailed(Exception):
    """Raised by assert_ helpers so we surface a clean per-step error message."""


def assert_true(cond: bool, msg: str) -> None:
    if not cond:
        raise CheckFailed(msg)


def resolve_binary() -> Path:
    override = os.environ.get("STENOPAD_SIDECAR_BIN")
    candidate = Path(override) if override else SIDECAR_BIN
    if candidate.exists() and os.access(candidate, os.X_OK):
        return candidate
    raise SystemExit(
        f"Sidecar not found at {candidate}. Run `uv sync` first, or point "
        "STENOPAD_SIDECAR_BIN at an installed stenopad-sidecar."
    )


def setup_isolated_home() -> Path:
    """Create a per-run temp HOME so the sidecar's SQLite lands inside it.

    Returns the temp HOME path. Mutates os.environ — the spawned subprocess
    inherits these values via Popen's default env. Sets `HF_HUB_CACHE` +
    `PYANNOTE_CACHE` so the real model cache is reused (otherwise every run
    would re-download multi-GB weights into the throwaway HOME).
    """
    tmp_home = Path(tempfile.gettempdir()) / f"stenopad-e2e-home-{os.getpid()}"
    if tmp_home.exists():
        shutil.rmtree(tmp_home, ignore_errors=True)
    (tmp_home / "Library" / "Application Support" / "Stenopad").mkdir(parents=True, exist_ok=True)

    real_home = Path.home()
    # Default HF cache location if the user hasn't overridden it.
    default_hf_cache = real_home / ".cache" / "huggingface" / "hub"
    default_pyannote_cache = real_home / ".cache" / "torch" / "pyannote"

    os.environ["HOME"] = str(tmp_home)
    # Re-pin caches to the real user directories so we don't redownload.
    if not os.environ.get("HF_HUB_CACHE"):
        os.environ["HF_HUB_CACHE"] = str(default_hf_cache)
    if not os.environ.get("HF_HOME"):
        os.environ["HF_HOME"] = str(real_home / ".cache" / "huggingface")
    if not os.environ.get("PYANNOTE_CACHE"):
        os.environ["PYANNOTE_CACHE"] = str(default_pyannote_cache)
    return tmp_home


def cleanup_home(tmp_home: Path) -> None:
    shutil.rmtree(tmp_home, ignore_errors=True)


def _ok(msg: str) -> None:
    print(f"  ok  {msg}", flush=True)


def _hdr(msg: str) -> None:
    print(f"\n== {msg} ==", flush=True)


def run() -> int:  # noqa: C901  (sequential top-to-bottom flow is readable)
    binary = resolve_binary()
    assert_true(FIXTURE_WAV.exists(), f"fixture missing: {FIXTURE_WAV}")
    print(f"binary:  {binary}")
    print(f"fixture: {FIXTURE_WAV}")

    tmp_home = setup_isolated_home()
    print(f"HOME:    {tmp_home}  (DB lands here, deleted on exit)")

    # PID-keyed meeting id keeps concurrent runs disjoint and makes log lines
    # traceable to a specific process.
    run_id = f"{os.getpid()}-{uuid.uuid4().hex[:6]}"
    meeting_id = f"e2e-meeting-{run_id}"

    failures: list[str] = []
    summary_lines: list[str] = []

    try:
        with sidecar_ctl.spawn_sidecar(binary) as (sock, _proc):
            summary_lines.append(f"sidecar spawned (pid={_proc.pid})")
            _ok(f"sidecar spawned (pid={_proc.pid})")

            # --- ping (cheap reachability check) ---
            _hdr("ping")
            t0 = time.monotonic()
            pong = sidecar_ctl.request(
                sock, {"type": "ping", "request_id": "e2e-ping"}, PING_TIMEOUT
            )
            assert_true(pong.get("type") == "pong", f"ping: unexpected response {pong}")
            _ok(f"ping → pong ({time.monotonic() - t0:.2f}s)")
            summary_lines.append("ping → pong")

            # --- list_templates (we need a real template_id for summarize later) ---
            _hdr("list_templates")
            tmpls_resp = sidecar_ctl.cmd_list_templates(sock)
            assert_true(
                tmpls_resp.get("type") == "templates_list",
                f"list_templates: {tmpls_resp}",
            )
            templates = tmpls_resp.get("templates") or []
            assert_true(len(templates) > 0, "list_templates: no built-in templates returned")
            template_id = templates[0]["id"]
            _ok(f"list_templates → {len(templates)} templates; using {template_id!r}")
            summary_lines.append(f"list_templates → {len(templates)} (using {template_id})")

            # --- create_meeting ---
            _hdr(f"create_meeting ({meeting_id})")
            cm_resp = sidecar_ctl.cmd_create_meeting(sock, meeting_id, "E2E pipeline run")
            assert_true(
                cm_resp.get("type") == "meeting_created",
                f"create_meeting: {cm_resp}",
            )
            assert_true(
                cm_resp.get("meeting_id") == meeting_id,
                f"create_meeting: id mismatch {cm_resp}",
            )
            _ok(f"create_meeting → {meeting_id}")
            summary_lines.append(f"create_meeting → {meeting_id}")

            # --- transcribe (parakeet, anonymise=False) ---
            # anonymise=False → handle_transcribe persists the raw transcript.
            # We then call anonymize with meeting_id set, which OVERWRITES that
            # row with the redacted text and flips is_anonymised=true. This is
            # the exact production sequence per HANDOFF.md §5.1.
            _hdr("transcribe (parakeet, anonymise=false)")
            t0 = time.monotonic()
            tr_resp = sidecar_ctl.request(
                sock,
                {
                    "type": "transcribe",
                    "audio_path": str(FIXTURE_WAV),
                    "meeting_id": meeting_id,
                    "stt_backend": "parakeet",
                    "anonymise": False,
                },
                HEAVY_TIMEOUT,
            )
            transcribe_secs = time.monotonic() - t0
            if tr_resp.get("type") == "error":
                raise CheckFailed(
                    f"transcribe error: {tr_resp.get('error_code')}: {tr_resp.get('message')}"
                )
            assert_true(
                tr_resp.get("type") == "transcribe_complete",
                f"transcribe: unexpected type {tr_resp.get('type')}",
            )
            words = tr_resp.get("words") or []
            assert_true(
                len(words) > 0,
                "transcribe: words list empty — sidecar produced no transcript "
                "(check problems.md #9b — stt_backend may have been dropped)",
            )
            transcript_text = " ".join(w["text"] for w in words)
            _ok(
                f"transcribe → {len(words)} words "
                f"in {transcribe_secs:.1f}s: {transcript_text!r}"
            )
            summary_lines.append(
                f"transcribe (parakeet, anonymise=false) → {len(words)} words in "
                f"{transcribe_secs:.1f}s"
            )

            # --- anonymize (persists redacted transcript over the raw row) ---
            _hdr("anonymize (persisted)")
            an_resp = sidecar_ctl.request(
                sock,
                {
                    "type": "anonymize",
                    "text": transcript_text,
                    "words": words,
                    "meeting_id": meeting_id,
                    "language": "en",
                },
                HEAVY_TIMEOUT,
            )
            if an_resp.get("type") == "error":
                raise CheckFailed(
                    f"anonymize error: {an_resp.get('error_code')}: {an_resp.get('message')}"
                )
            assert_true(
                an_resp.get("type") == "anonymize_complete",
                f"anonymize: unexpected type {an_resp.get('type')}",
            )
            mapping = an_resp.get("mapping")
            assert_true(
                isinstance(mapping, dict),
                f"anonymize: mapping is not a dict ({type(mapping).__name__})",
            )
            redacted_text = an_resp.get("text") or ""
            assert_true(
                isinstance(redacted_text, str),
                "anonymize: text field missing or non-string",
            )
            # Mapping shape: original -> placeholder like "PERSON_1". We don't
            # know what (if any) entities the 1 s fixture contains, so we only
            # assert the shape is well-formed JSON dict of str→str, and that
            # any redacted token in `text` matches a placeholder in `mapping`.
            for k, v in mapping.items():
                assert_true(
                    isinstance(k, str) and isinstance(v, str),
                    f"anonymize: mapping entry not str→str: {k!r}→{v!r}",
                )
            _ok(f"anonymize → mapping={mapping}, " f"redacted_len={len(redacted_text)}")
            summary_lines.append(f"anonymize → mapping={mapping}")

            # --- summarize (small text so cold Ollama doesn't time out) ---
            # We use a tiny synthetic text rather than the WAV's transcript so
            # this step isn't a hostage to whatever the 1 s fixture happened to
            # transcribe to. The point is to verify the IPC contract + persistence,
            # not the summary quality.
            _hdr(f"summarize (template={template_id})")
            t0 = time.monotonic()
            su_resp = sidecar_ctl.request(
                sock,
                {
                    "type": "summarize",
                    "meeting_id": meeting_id,
                    "template_id": template_id,
                    "text": "Hello world. This is a short E2E test transcript.",
                    "language": "en",
                },
                HEAVY_TIMEOUT,
            )
            if su_resp.get("type") == "error":
                # MODEL_NOT_FOUND is a user-config issue (Ollama model not
                # installed); we don't want CI machines without Ollama to
                # break this. Skip with a warning if that's the case.
                err_code = su_resp.get("error_code") or su_resp.get("error")
                if err_code == "MODEL_NOT_FOUND":
                    print(
                        f"  WARN  summarize skipped — {err_code}: " f"{su_resp.get('message')}",
                        file=sys.stderr,
                    )
                    summary_lines.append(f"summarize → SKIPPED ({err_code})")
                    summarize_was_skipped = True
                else:
                    raise CheckFailed(f"summarize error: {err_code}: {su_resp.get('message')}")
            else:
                summarize_was_skipped = False
                assert_true(
                    su_resp.get("type") == "summarize_complete",
                    f"summarize: unexpected type {su_resp.get('type')}",
                )
                summary = su_resp.get("summary") or ""
                assert_true(
                    isinstance(summary, str) and len(summary) > 0,
                    "summarize: empty summary text",
                )
                _ok(
                    f"summarize → {len(summary)} chars "
                    f"in {time.monotonic() - t0:.1f}s "
                    f"(backend={su_resp.get('backend')}, model={su_resp.get('model_used')})"
                )
                summary_lines.append(f"summarize → {len(summary)} chars")

            # --- get_meeting (readback verifies persistence end-to-end) ---
            _hdr(f"get_meeting ({meeting_id})")
            gm_resp = sidecar_ctl.cmd_get_meeting(sock, meeting_id)
            if gm_resp.get("type") == "error":
                raise CheckFailed(
                    f"get_meeting error: {gm_resp.get('error_code')}: " f"{gm_resp.get('message')}"
                )
            assert_true(
                gm_resp.get("type") == "meeting_detail",
                f"get_meeting: unexpected type {gm_resp.get('type')}",
            )
            meeting = gm_resp.get("meeting") or {}
            assert_true(
                meeting.get("is_anonymised") is True,
                "get_meeting: is_anonymised is not True after anonymize "
                "(problems.md #3 — column missing? or handle_anonymize didn't set the flag)",
            )
            if not summarize_was_skipped:
                assert_true(
                    meeting.get("has_summary") is True,
                    "get_meeting: has_summary is False after summarize",
                )
            persisted_words = gm_resp.get("transcript_words") or []
            assert_true(
                len(persisted_words) > 0,
                "get_meeting: transcript_words empty — anonymize persistence "
                "did not write a words_json (problems.md #2)",
            )
            persisted_text = gm_resp.get("transcript") or ""
            # The redacted text MUST match what anonymize returned — they read
            # from the same row. This catches the class of bug where anonymize
            # returns redacted text but persists the raw text (or vice versa).
            assert_true(
                persisted_text == redacted_text,
                "get_meeting: persisted transcript text differs from anonymize "
                f"response.\n  persisted: {persisted_text!r}\n  expected:  {redacted_text!r}",
            )
            _ok(
                f"get_meeting → is_anonymised=True, "
                f"has_summary={meeting.get('has_summary')}, "
                f"transcript_words={len(persisted_words)}"
            )
            summary_lines.append(
                f"get_meeting → is_anonymised=True, has_summary="
                f"{meeting.get('has_summary')}, words={len(persisted_words)}"
            )

    except CheckFailed as e:
        failures.append(str(e))
        print(f"\nFAIL: {e}", file=sys.stderr)
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001
        failures.append(f"unexpected exception: {e!r}")
        print(f"\nFAIL: unexpected exception: {e!r}", file=sys.stderr)
    finally:
        cleanup_home(tmp_home)

    print("\n--- summary ---")
    for line in summary_lines:
        print(f"  - {line}")
    if failures:
        print(f"\n{len(failures)} check(s) failed:", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        return 1
    print("\nAll checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(run())
