# ADR 0002 — Keep the Swift helper; add browser capture as a fallback

**Status:** accepted · 2026-08-26

## Context

The whole product depends on capturing *other applications'* audio — the Teams
or Zoom call being transcribed. On macOS the only API that does this is Core
Audio's process tap (`CATapDescription`, 14.4+), which the existing Swift
helper already uses.

The browser alternatives do not reach it. `getDisplayMedia({audio: true})`
captures a shared *tab's* audio, and from Chrome 141 a window's or screen's
audio on macOS 14.2+ — but not isolated per-application, and only after the
user picks a surface and ticks "Share audio" in a modal, every session.
`chrome.tabCapture` in an extension is silent but tab-only, so a native
meeting client is invisible to it.

## Decision

Hybrid. Python spawns the existing `stenopad-audio` binary as the default
path. When the binary is absent, the SPA records in the browser with
`getUserMedia` + best-effort `getDisplayMedia`, uploads the chunks, and the
server transcodes to the same WAV format.

The choice is made once per session by a `capture_mode` command, cached before
the Record click so that `getDisplayMedia`'s user-activation requirement is
still satisfied.

## Alternatives rejected

- **Browser capture only.** Zero install, but silently cannot record the
  meeting the product exists to record.
- **Native only.** Simplest, but the app is unusable until a Swift toolchain
  or a prebuilt binary is present.
- **Rewrite the helper in Python.** Core Audio process taps have no usable
  Python binding; this is a large project with no upside over a 288 KB binary
  that already works.

## Consequences

- Two capture code paths to maintain, but they converge: both end in
  `state: stopped` and `complete`, so no view branches on which recorder ran.
- The fallback needs ffmpeg, which is not otherwise a dependency. It fails
  loud with an install hint.
- The prebuilt helper is committed (`native/`), so a fresh clone gets the good
  path without a Swift toolchain.
- The helper is aarch64-apple-darwin only. Other platforms get the browser
  path, degraded.
