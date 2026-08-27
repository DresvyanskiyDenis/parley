# The port: Tauri desktop app → localhost web app

The original lives at `~/MyProjects/Schwätzle`. This document is the diff.

## What the port actually was

Mostly deletion. The engine and the UI were already separated from the shell by
a JSON protocol; the shell was the only part that had to change.

| Layer | Before | After |
| --- | --- | --- |
| Engine | 6,600 lines of Python | unchanged, 7,553 lines with the new web module |
| UI | 11,200 lines of React | unchanged except the transport layer |
| Shell | 2,097 lines of Rust + Tauri | 909 lines of Python (FastAPI) |
| Capture | Swift helper, spawned by Rust | Swift helper, spawned by Python |
| Packaging | PyInstaller + DMG + codesign + notarisation | `uv sync`, `pnpm build` — plus `make app` for a one-dir `.app` |
| Desktop E2E | WebdriverIO + tauri-driver | dropped |

## What replaced what

| Tauri | Web |
| --- | --- |
| `invoke('ipc_summarize', {args})` | `call('summarize', args)` over one WebSocket |
| `listen('ml:progress', e => e.payload)` | `listen('ml:progress', payload => …)` — the transport unwraps |
| `emit(event, payload)` | `broadcast` command, relayed by the server to every tab |
| `convertFileSrc(path)` | `GET /media?path=…&t=…` with a traversal guard |
| Second `WebviewWindow` for the overlay | `window.open` pop-up |
| `getCurrentWindow().startDragging()` | gone — the browser moves its own window |
| Rust `Command` spawning the Swift helper | `stenopad/web/audio.py` |
| PyInstaller sidecar binary | the `stenopad-sidecar` console script in the venv |

## Bugs found and fixed on the way

Not port fallout — pre-existing defects the port exposed:

- **`STENOPAD_DATA_DIR` was never read.** The e2e fixture had been setting it
  for a long time; `app_support_dir()` ignored it, so "isolated" subprocess
  tests wrote to the user's real library. Now honoured.
- **A log line went to stdout in stdio mode.** `"loaded N persisted settings
  from disk"` landed in the middle of the JSON protocol stream whenever the
  user had settings on disk. Moved to stderr.
- **Two test doubles had drifted from their subjects** — a fake transcriber
  returning dicts where the handler reads `Word` attributes, and a fake NER
  detector still implementing the old `detect_persons` name.
- **The global mutex.** The Rust shell serialised sidecar requests, so a long
  transcription blocked its own progress events. Per-message `asyncio.Task`
  dispatch removes the class of bug rather than the instance.

## What was gained

- **No packaging.** No PyInstaller spec, no DMG, no codesigning identity, no
  notarisation wait, no Gatekeeper quarantine bug reports. *(Half of this was
  given back on 2026-08-27: `make app` builds a one-dir `.app` again, because
  colleagues need something to double-click. Still unsigned — see
  `docs/adr/0006`.)*
- **No Rust.** 2,097 lines of shell code that mostly forwarded JSON, gone.
- **Real observability.** The whole protocol is visible in the browser's
  network tab.
- **Cheaper tests.** The desktop E2E tier needed a driver and a window; the
  same coverage is now `TestClient` + `websocket_connect`.
- **A fallback that did not exist.** Browser capture works with no native
  helper at all — degraded, but installable by anyone.

## What was lost

Honest list. None of these are hidden behind a "coming soon".

| Feature | Status | Why |
| --- | --- | --- |
| Menu-bar recording indicator (FR-A4) | **gone** | No tray API in a browser tab. The overlay pop-up is the visual substitute. |
| Global keyboard shortcuts | **gone** | A page only receives keys while focused. |
| Custom titlebar drag / traffic-light inset | **gone** | The browser owns its chrome. The accent bar stayed; the drag strip did not. |
| Always-on-top overlay | **degraded** | A pop-up can be raised but not pinned above other apps. |
| Native file dialogs | **degraded** | `reveal_in_finder` still works (server-side `open -R`); pickers are browser pickers. |
| Single-click install | **changed** | `make install && make web` instead of a DMG. |
| Offline first run | **unchanged** | Still fully local; only the delivery mechanism changed. |

Browser capture specifically cannot record another application's audio on
macOS — that is a platform limitation, not an implementation gap, and it is
precisely why the Swift helper is kept as the default path.

## Files that did not come across

`app/src-tauri/` (all of it), `wdio.conf.ts`, the WebdriverIO dev
dependencies, `@tauri-apps/*`, `scripts/auto_e2e.py`,
and the DMG/notarisation targets in the old Makefile.
