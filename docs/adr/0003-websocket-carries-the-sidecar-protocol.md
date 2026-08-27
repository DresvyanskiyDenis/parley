# ADR 0003 — The WebSocket carries the existing protocol verbatim

**Status:** accepted · 2026-08-26

## Context

`models/messages.py` defines 32 request types and 36 response types as Pydantic
discriminated unions. The Tauri build exposed each one as a separate Rust
`#[command]` (`ipc_summarize`, `ipc_search`, …), each with a hand-written
signature that had to match the Python model by parameter *name*. Drift between
the three layers was a recurring source of bugs.

## Decision

One WebSocket at `/ws`. What goes out is an `IncomingMessage`; what comes back
is an `OutgoingMessage`. `Dispatcher`, `handlers`, `jobs` and the ML stack are
untouched. Requests correlate by `job_id`; progress arrives as separate
messages carrying the same id.

Shell-level concerns the Dispatcher knows nothing about — recording,
device enumeration, `reveal_in_finder`, cross-tab `broadcast` — are handled in
`app.py` and answer with a uniform `web_ack` envelope.

Each incoming message is dispatched as its own `asyncio.Task`.

## Alternatives rejected

- **REST endpoint per command.** 32 routes, each duplicating a model that
  already exists, plus a separate SSE channel for progress. More surface, same
  drift problem.
- **One HTTP POST plus SSE.** Two connections to keep alive and correlate, and
  no natural place for the client-to-server streaming the recording path wants.
- **Serialise requests behind a lock**, as the Rust shell did. This is what
  deadlocked: a 40-minute transcription blocked the progress events reporting
  on it. Per-message tasks remove the class of bug.

## Consequences

- Adding a feature means adding a message type, a handler, and an `ipc.ts`
  wrapper — no fourth place to keep in sync.
- `scripts/sidecar_ctl.py` still drives the same engine headlessly, so a
  regression can be reproduced without a browser.
- Handlers must be genuinely concurrent-safe. They already were: the engine
  serialises per-job through `JobManager`, not per-connection.
