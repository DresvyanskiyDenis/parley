# ADR 0001 — Ship a localhost web app, not a desktop app

**Status:** accepted · 2026-08-26

## Context

Stenopad shipped as a Tauri 2 desktop app. The engine (Python) and the UI
(React) were already decoupled by a JSON protocol; the Rust shell in between
did three things — spawn the sidecar, spawn the Swift capture helper, and
forward events to the webview.

That shell cost far more than it did. Every release needed PyInstaller, a DMG,
a codesigning identity, notarisation, and Gatekeeper troubleshooting. The
desktop E2E tier needed `tauri-driver` and a real window. And the shell had its
own class of bug: it serialised sidecar requests behind a global mutex, so a
long transcription blocked the progress events reporting on it.

## Decision

Replace the Rust shell with a FastAPI server on 127.0.0.1 that serves the same
SPA and bridges it to the same Python engine over one WebSocket. The user runs
`stenopad-web`; a browser tab opens.

## Alternatives rejected

- **Keep Tauri, fix the mutex.** Fixes one bug, keeps the packaging tax and
  the driver-based test tier.
- **Browser extension.** Its one unique power is silent `chrome.tabCapture`,
  which is strictly weaker than a Core Audio process tap — it cannot hear a
  native Teams or Zoom client at all. It also cannot run the Python engine, so
  a local server would still be required. Two moving parts instead of one.
- **Electron.** Trades a small Rust shell for a large Chromium one and keeps
  every packaging problem.

## Consequences

- 2,097 lines of Rust deleted; ~900 lines of Python added.
- No packaging step at all; `uv sync` and `pnpm build` are the install.
- The whole protocol is inspectable in the browser's network tab.
- Desktop-only affordances are lost: menu-bar indicator, global shortcuts,
  always-on-top overlay, custom titlebar. Enumerated in `docs/PORT.md`.
- A listening socket now exists on the user's machine, which is a new attack
  surface. Addressed in ADR 0004.
