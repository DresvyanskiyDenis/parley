# AGENTS.md — Stenopad Web

Read this before touching anything. It is the shortest path from "cold context"
to "safe to change code".

## What this is

A local meeting recorder and transcriber: capture system + microphone audio,
transcribe on-device, diarise, anonymise, summarise with a local LLM, search.
Everything runs on the user's Mac; nothing leaves it.

It used to be a Tauri desktop app. This repo is the **browser port**: the same
Python engine, the same React UI, served by FastAPI on localhost and opened in
a browser tab. See `docs/PORT.md` for exactly what changed.

## Repo map

| Path | What lives there |
| --- | --- |
| `src/stenopad/` | The engine. STT, diarisation, NER, summarisation, storage, export, templates. Ported verbatim — **do not** rename the package. |
| `src/stenopad/sidecar/` | The JSON-lines protocol: `dispatcher.py` routes, `handlers.py` does the work, `server.py` is the stdio/socket entrypoint. |
| `src/stenopad/models/messages.py` | The wire protocol. Pydantic discriminated unions: `IncomingMessage` (requests) and `OutgoingMessage` (responses/events). One source of truth for both transports. |
| `src/stenopad/web/` | The FastAPI shell that replaced the Rust host. ~900 lines against 2,097 lines of Rust. |
| `web/src/` | React 18 + Zustand + TanStack Router + Tailwind v4 SPA. |
| `web/src/lib/transport.ts` | The WebSocket client. Everything the UI sends or receives goes through here. |
| `native/` | The Swift capture helper: sources plus a prebuilt `stenopad-audio-aarch64-apple-darwin`. |
| `tests/` | `unit/`, `integration/`, `e2e/`, `fixtures/`. |
| `scripts/sidecar_ctl.py` | Drives the sidecar headlessly — every "button" without a browser. |

## Run it

```bash
make install          # uv sync + pnpm install (no ML — boots, cannot transcribe)
make install-ml       # add whisper, parakeet, pyannote, gliner (~5 GB of wheels)
make web              # build the SPA, start the server, open the browser
make dev              # Vite HMR; run `uv run stenopad-web --no-browser` alongside
make llama            # vendor llama-server + dylibs into native/ (for `make app`)
make app              # build dist/Stenopad.app — one-dir, code only, no weights
```

Weights are never bundled. A fresh install downloads them into the default
HuggingFace cache from Settings → "Download all models". See `docs/adr/0006`.

## Gates — all of these must be green before you claim done

```bash
make verify           # ruff + black + mypy(strict) + tsc --noEmit
make test             # pytest unit+integration, vitest
./scripts/autocheck.sh    # everything, one PASS/FAIL summary
```

## Invariants — breaking these breaks the app

1. **The protocol is the contract.** `IncomingMessage`/`OutgoingMessage` in
   `models/messages.py` is what the WebSocket carries, unchanged. Adding a
   feature means adding a message type there first, then a handler, then an
   `ipc.ts` wrapper. Do not invent a side channel.
2. **`get_settings()`, never a captured `_SETTINGS`.** Module-level capture
   happens at import time and freezes the user's settings at launch. Handlers
   must call `get_settings()` per request.
3. **`speakers` has a composite primary key** `(meeting_id, speaker_id)`.
   Speaker ids are only unique within a meeting.
4. **Templates live in `src/stenopad/templates/defaults/*.md`.** The DB is a
   cache that `reconcile_builtins()` rebuilds. Editing DB rows is not editing
   templates.
5. **The client never names a file.** `recording_start` takes a meeting id;
   the server derives the path under the app's audio directory. `/media` and
   `reveal_in_finder` both refuse paths outside that root. Loosening this
   turns a localhost server into a file-read primitive.
6. **One request, one `asyncio.Task`.** A 40-minute transcription must not
   block the socket the progress bar reads from. The Rust shell serialised
   requests behind a global mutex and deadlocked; do not reintroduce that.
7. **The Swift helper matches argument keys by exact string** — `outputPath`,
   `inputDeviceUID`. camelCase, not snake_case. Getting this wrong fails
   silently: the helper records with defaults.
8. **Ollama needs `/api/chat` with `"think": false`.** The generate endpoint
   and thinking-enabled models both break the summary path.
9. **Never commit unless asked. Never skip git hooks. Never `-i` on git.**

## Gotchas that cost time before

- **Frontend events are payloads, not envelopes.** Tauri's `listen` delivered
  `{payload}`; `transport.listen` hands the payload straight to the callback.
  Any `e.payload` in a listener is a porting mistake.
- **`ollama_pull_progress` and `prefetch_model_progress` both dispatch on the
  singular `ml-progress` channel** carrying the raw message, because
  `OllamaModelPicker` switches on `type` itself. Every other stream uses
  `ml:progress` / `ml:token`.
- **An `error` response does two things**: it broadcasts `ml:error` *and*
  rejects the originating call's promise. Views rely on both halves.
- **`window.open` needs user activation.** The recording overlay is opened in
  the click handler, before any `await`. Opening it from an effect gets it
  blocked as a pop-up.
- **The SPA is served by `app.frontend()`, not a `StaticFiles` mount.**
  `StaticFiles(html=True)` only serves index.html for *directory* paths, so
  reloading on a client-side route like `/library` 404s. `frontend()` falls
  back for navigations and still 404s a missing asset — which is what you
  want, because a missing bundle answering 200 with HTML surfaces as a syntax
  error somewhere far away.
- **`STENOPAD_DATA_DIR` overrides the storage root.** Tests use it; so can
  you, to avoid trampling a real library.
- **ruff is pinned to the 0.15 line.** 0.16 widened the default rule set and
  the ported engine was written against 0.15. Bumping is a deliberate cleanup.
- **`huggingface_hub` is pinned `<1.0`.** pyannote 3.4 still calls
  `hf_hub_download(use_auth_token=...)`, which hub 1.0 deleted — diarisation
  dies with a `TypeError` before it starts. Unpinning needs pyannote to ship
  the rename to `token` first.
- **HF downloads can 403 on the Xet CDN.** `HF_HUB_DISABLE_XET=1` gets them
  through when the normal path stalls.

## Where to read next

- `docs/ARCHITECTURE.md` — how the pieces fit, and why.
- `docs/PORT.md` — the Tauri → browser diff, including what was lost.
- `docs/CURRENT_STATE.md` — what works today, what does not.
- `docs/DESIGN.md` — the design system. Every UI change answers to it.
- `docs/adr/` — the decisions, with the alternatives that were rejected.
