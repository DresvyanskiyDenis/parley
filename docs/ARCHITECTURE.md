# Architecture

## The shape of it

```
  Browser tab (localhost:8477)
  ┌──────────────────────────────────────────┐
  │  React SPA           web/src/            │
  │    lib/transport.ts  ──── WebSocket ─────┼──┐
  │    lib/capture.ts                        │  │
  │      ├─ native  → recording_* messages   │  │
  │      └─ browser → MediaRecorder + POST   │  │
  └──────────────────────────────────────────┘  │
                                                │
  Python process (uvicorn, 127.0.0.1)           │
  ┌─────────────────────────────────────────────▼──────────────┐
  │  stenopad/web/app.py                                     │
  │    ├─ WEB_COMMANDS ──→ AudioHelper ──→ stenopad-audio    │
  │    │                    (Swift, Core Audio process tap)    │
  │    ├─ UploadManager ──→ ffmpeg ──→ 16 kHz stereo WAV       │
  │    └─ everything else ──→ Dispatcher ──→ handlers          │
  │                                            │               │
  │  stenopad/  stt · diarization · ner · summarize · export │
  │               storage (SQLite + FTS5) · templates · audit  │
  └────────────────────────────────────────────────────────────┘
```

## One protocol, two transports

`src/stenopad/models/messages.py` defines the whole vocabulary as two
Pydantic discriminated unions: `IncomingMessage` (32 request types) and
`OutgoingMessage` (36 response and event types). Both the legacy stdio sidecar
and the web server validate against the same adapter, so a message that works
in `scripts/sidecar_ctl.py` works in the browser and vice versa.

The WebSocket carries that protocol verbatim. `web/src/lib/ipc.ts` is a thin
typed wrapper — `call('summarize', args)` sends `{type: 'summarize', job_id,
...args}` and resolves when a response with that `job_id` comes back.

Requests are correlated by `job_id`; long-running work reports progress as
separate `progress` messages carrying the same id. That is why every request
gets its own `asyncio.Task`: a transcription and its progress bar share one
socket, and serialising them deadlocks (it did, in Rust).

### Message families

| Family | Handled by | Examples |
| --- | --- | --- |
| Engine | `Dispatcher` → `handlers` | `transcribe`, `diarize`, `summarize`, `search`, `export`, templates, settings |
| Shell | `_handle_web_command` in `app.py` | `recording_*`, `list_input_devices`, `capture_mode`, `reveal_in_finder`, `broadcast` |

Shell commands answer with a uniform `web_ack` envelope. They exist because
they were the Rust host's job: talking to the OS, not to the model stack.

## Audio capture

Two paths, chosen once per session by the `capture_mode` command.

**Native (default).** Python spawns `native/stenopad-audio`, a Swift binary
using Core Audio's process tap (`CATapDescription`, macOS 14.4+). It speaks
JSON-lines over stdin/stdout: commands in (`start`, `pause`, `resume`, `stop`,
`shutdown`), events out (`state`, `level`, `complete`, `error`). Events are
broadcast to every open tab as `audio_event` frames. This is the only path on
macOS that can record another application's audio — a browser cannot.

**Browser (fallback).** When the helper is missing, `getUserMedia` provides the
microphone and `getDisplayMedia` *may* provide a shared surface's audio if the
user ticks "Share audio". They are mixed through an `AudioContext` and recorded
with `MediaRecorder`, whose chunks are POSTed to `/api/upload/chunk` as they
are produced — so a crashed tab still leaves the audio on disk. `finish`
transcodes to 16 kHz stereo PCM WAV with ffmpeg, the one format the rest of the
pipeline reads.

Both paths end in the same two events, `state: stopped` and `complete`, so no
view knows which recorder produced the file.

## The engine

Untouched by the port. In pipeline order:

- **STT** — `mlx-whisper` for the final pass, `parakeet-mlx` for the live
  window. Both return `Word` objects with timings.
- **Diarisation** — pyannote, producing speaker segments; alignment merges
  them onto the word stream.
- **Anonymisation** — GLiNER detects persons/orgs/locations; the pipeline
  substitutes them in place.
- **Summarisation** — Ollama or `mlx-lm`, driven by Markdown templates whose
  source of truth is `templates/defaults/*.md`.
- **Storage** — SQLite with FTS5 for search, `aiosqlite` for async access.
  `speakers` is keyed on `(meeting_id, speaker_id)`.
- **Export** — Markdown, PDF, DOCX, text, Confluence.

## Windows and state

The floating recording overlay was a second Tauri `WebviewWindow`; it is now a
pop-up opened with `window.open`. The two windows have separate Zustand stores,
so they stay in sync the way they always did — by events. `transport.emit`
sends a `broadcast` command, the server relays it to every open socket as an
`app_event`, and both windows hear it.

## Security

The server listens on 127.0.0.1 only, but a listening socket on a laptop is
reachable by every page that laptop visits. Three independent defences:

1. **Host-header allowlist** — defeats DNS rebinding, where an attacker's
   domain resolves to 127.0.0.1 to become same-origin with us. The browser
   still sends their name in `Host`.
2. **Per-session bearer token** — 256 bits, minted at launch, handed over in
   the URL the launcher opens. No CORS headers are ever emitted, so a drive-by
   page cannot read responses even if it can send requests.
3. **Origin check on the WebSocket** — CORS does not cover WebSockets, and a
   hostile page *can* open one cross-origin.

Plus the path rule: the client never names a file. `recording_start` takes a
meeting id and the server derives the location; `/media` and
`reveal_in_finder` resolve and reject anything outside the storage root.

## Boot sequence

`create_app`'s lifespan mirrors the sidecar's `main()`, in this order:

1. `ensure_layout()` — create the storage tree (honours `STENOPAD_DATA_DIR`).
2. `get_settings().load_overrides_from_disk(...)` — hydrate before any handler
   runs. The SPA pushes its own copy on boot and wins on conflict.
3. `Database.connect()` + `apply_schema()`.
4. `TemplateManager.reconcile_builtins()` — seeds an empty DB *and* prunes
   built-ins removed since the last version.
5. Construct the `Hub`, `JobManager`, `Dispatcher` and `AudioHelper`.

On shutdown the helper is asked politely, then killed, and the DB is closed.
