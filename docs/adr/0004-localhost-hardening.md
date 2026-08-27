# ADR 0004 — Three independent defences on the localhost server

**Status:** accepted · 2026-08-26

## Context

Binding to 127.0.0.1 stops traffic from other machines. It does **not** stop
the browser on this machine: every page the user visits can issue requests to
localhost, and with DNS rebinding an attacker's domain can be made to resolve
to 127.0.0.1 so their page becomes same-origin with us. The server can read and
write the user's meeting recordings, so this matters.

## Decision

Three defences, none sufficient alone:

1. **Bind to 127.0.0.1.** Nothing off-machine reaches us.
2. **Host-header allowlist** — `127.0.0.1:<port>`, `localhost:<port>`,
   `[::1]:<port>`. A rebound request still carries the attacker's name in
   `Host`. Anything else gets 403.
3. **Per-session bearer token** — 256 bits from `secrets.token_urlsafe`,
   minted at launch, handed to the browser in the URL the launcher opens,
   compared with `hmac.compare_digest`. No CORS headers are ever emitted, so a
   drive-by page cannot read a response even if it manages to send a request.

`docs_url`, `redoc_url` and `openapi_url` are all `None`. The schema is free
reconnaissance — it names the upload endpoints and `/media` to any page that
can reach us — and nothing here is a public API.

WebSocket upgrades additionally check `Origin`, because CORS does not apply to
WebSockets and a hostile page *can* open one cross-origin.

Alongside these, a path rule: **the client never names a file.**
`recording_start` takes a meeting id and the server derives the location;
`/media` and `reveal_in_finder` resolve the argument and refuse anything
outside the storage root.

## Alternatives rejected

- **Token only.** A token in a URL leaks through history and `Referer`; the
  host check is what survives that.
- **CORS allowlist instead of a Host allowlist.** CORS governs who may *read*
  a response, not who may reach the server, and does not apply to WebSockets
  at all.
- **OS keychain or a login page.** Real authentication for a single-user local
  tool the user just launched themselves; cost with no matching threat.

## Consequences

- The URL must carry the token, so the launcher opens the browser rather than
  the user typing an address. The SPA stashes it in `sessionStorage`, and the
  overlay pop-up gets its own copy in its URL.
- A `403` on a request that "should work" is almost always a `Host` header —
  a reverse proxy in front of this server would need its own allowlist entry.
- The token is per-process: restarting the server invalidates open tabs. They
  reconnect and fail; the fix is to reopen the printed URL.
