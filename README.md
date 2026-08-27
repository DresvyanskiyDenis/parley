# Parley

> *A parley is a talk held between parties to reach an understanding* — which
> is what a meeting is when it goes well, and what the minutes claim happened
> when it doesn't.

A fully-local meeting recorder, transcriber and minute-taker that runs in your browser.

Records your microphone **and** whatever your Mac is playing (Teams, Zoom, Meet, in-person), transcribes it with a local speech model, and writes meeting minutes with a local LLM. **Nothing leaves your machine.**

```bash
uv run parley-web
```

A tab opens at `http://127.0.0.1:8477`. That is the entire installation.

## Why a web app

This is a port of the Tauri desktop build. The ML core, the React UI and the
native audio-capture helper are unchanged; the Rust shell, the PyInstaller
bundle, the DMG, the code-signing and the Gatekeeper dance are gone.

| | Desktop (v0.1) | Web (v0.2) |
|---|---|---|
| Shell | Tauri 2 + Rust (2 097 LOC) | FastAPI (909 LOC) |
| Frontend ↔ backend | Tauri `invoke` + 32 contract tests | one WebSocket, same JSON protocol |
| Install | build → sign → notarise → DMG → drag → `xattr -dr` | `uv run parley-web`, or `make app` for a 1.0 GB `.app` |
| Update | rebuild + redistribute a 385 MB DMG | `git pull` |

## Audio capture

Two paths, because browsers cannot tap another application's audio:

1. **Native helper (default).** `native/parley-audio` — a 288 KB Swift
   binary using the Core Audio process-tap API (macOS 14.4+). Captures the
   microphone on the left channel and system audio on the right, with no
   picker dialog, including the Teams **desktop** app. The Python server
   spawns it and speaks JSON-lines over stdio.
2. **Browser fallback (zero install).** `getUserMedia` for the mic plus
   `getDisplayMedia` for a shared tab's audio. Works anywhere Chrome or Edge
   runs, but only captures meetings joined **in a browser tab**, and the user
   must pick the tab and tick "Share tab audio" each time.

## Requirements

- macOS 14.4+ on Apple Silicon (for the native helper; the fallback is looser)
- Python 3.12+ and [`uv`](https://docs.astral.sh/uv/)
- Chrome or Edge (Safari and Firefox cannot capture tab audio at all)
- An OpenAI-compatible LLM server for summarisation — or none, in which case
  the app starts its own `llama-server` against the GGUF it downloaded

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — how the pieces fit
- [`docs/PORT.md`](docs/PORT.md) — what changed from the Tauri build and why
- [`docs/CURRENT_STATE.md`](docs/CURRENT_STATE.md) — what works today, what does not
- [`docs/DESIGN.md`](docs/DESIGN.md) — the design system, and the references it is grounded in
- [`docs/adr/`](docs/adr/) — the decisions, and the alternatives that lost
- [`AGENTS.md`](AGENTS.md) — conventions for working in this repo

## Licence

MIT — see [LICENSE](LICENSE).
