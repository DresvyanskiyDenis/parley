# Current state

_Last verified: 2026-08-26, on the machine that ported it._

## Summary

The port is functionally complete and verified end to end: the browser opens,
the WebSocket carries the sidecar protocol, the Swift helper records through
Python, and a WAV lands in the app's audio directory. All gates are green.

**The full pipeline has now run end to end against real models** — transcribe,
diarise, align, anonymise, summarise, export and search, all on one recording,
over the real WebSocket. Details below. Everything from `transcribe` onwards is covered by
tests with fakes, and was working in the desktop build from which the engine
was copied unchanged.

## Gates

| Gate | Command | Result |
| --- | --- | --- |
| ruff | `uv run ruff check .` | pass |
| black | `uv run black --check .` | pass |
| mypy (strict) | `uv run mypy src` | pass, 62 files |
| pytest | `uv run pytest` | 422 passed, 6 skipped |
| tsc | `pnpm exec tsc --noEmit` | pass |
| vitest | `pnpm test` | 291 passed, 29 files |

## Verified by hand

Against a live server on 127.0.0.1:8477 with an isolated data directory:

- `GET /api/session` returns the storage root; no token → 401; `Host:
  evil.com` → 403.
- WebSocket `ping` → `pong`; `list_templates` → 2 built-ins;
  `list_meetings`, `list_models` → correct envelopes.
- `list_input_devices` → the real Core Audio device list, straight from the
  Swift helper.
- `recording_start` → `web_ack` with a server-chosen path, then `state:
  ready`, `state: recording`, **157 level events**, and on `recording_stop` a
  `complete` event with `durationSec: 5.80`. The 371 KB WAV is on disk.
- `GET /media` serves that WAV in full; `?path=/etc/passwd` → 403.

With `STENOPAD_AUDIO_BIN` pointed at nothing, on a second live server:

- `capture_mode` → `{mode: "browser", reason: "…does not point at a file"}`.
- A 4 s Opus `.webm` uploaded in 16 KB chunks through `/api/upload/start`,
  `/chunk` and `/finish` came back as a **2-channel, 16 kHz, 16-bit WAV**
  (64 000 frames, 256 KB), and `/media` served it byte-for-byte.
- The socket saw `state: recording`, `state: stopped` and `complete` with the
  path and `durationSec: 4.0` — the same three events the native path emits,
  which is why no view has to know which recorder ran.

## Full-pipeline run (2026-08-27)

One 7-second fixture, one server, one socket, real weights throughout:

| Stage | Result |
| --- | --- |
| `transcribe` (Whisper large-v3-turbo) | 20 words in 8.5 s — verbatim and correct |
| `diarize` (pyannote 3.1) | 1 segment, `SPEAKER_00` |
| `align` | 20 words carrying speaker labels and timings |
| `anonymize` (GLiNER) | `Alice Smith`→`[Person A]`, `Acme Corporation`→`[Organization A]`, `Berlin`→`[Location A]` |
| `summarize` (Ornith-1.0-35B via llama-swap) | correct 3-section minute; empty sections honestly `_None._` |

The default has since moved to Qwen3.5-4B — same output shape, 3.7 GB resident
instead of 22 GB. See `docs/adr/0005`.
| `export` | Markdown on disk with front-matter and the redacted transcript |
| `search` | FTS5 hits on transcript and summary, with `<mark>` snippets |

**Open question, not a bug I can call:** the transcript was anonymised but the
summary retained the real names, because the summary was generated from the raw
text — that is what the driver passed. Worth deciding whether anonymising a
meeting should also re-run or redact its summary; as it stands the summary can
carry PII the transcript no longer does.

## Fixed after the first green run

Two defects a peer research pass pointed at, both confirmed against the running
server before touching anything, both now covered by tests:

- **Deep links 404'd.** The SPA was on a `StaticFiles(html=True)` mount, which
  serves index.html for directory paths only. Reloading on `/library` or
  opening a bookmarked meeting URL returned 404. Tauri never exposed this — the
  webview loaded the shell once and never round-tripped. Now `app.frontend()`
  (FastAPI 0.141), which falls back for navigations and still 404s a missing
  asset.
- **`/openapi.json` answered 200 without a token.** `docs_url`/`redoc_url` were
  off but the schema was not, so the route map was readable by any page that
  could reach the server. `openapi_url=None`.

## By stage gate

Carried over from the desktop build; the port did not change any of it.

| Stage | Scope | State |
| --- | --- | --- |
| S1 | Audio capture (mic + system) + STT, raw transcript saved | code-complete; capture re-verified on the web build |
| S2 | Summarisation + default template, basic UI | code-complete |
| S3 | Multiple templates, editable in UI | code-complete |
| S4 | Diarisation + speaker labelling | code-complete |
| S5 | Anonymisation toggle | code-complete |
| S6 | Branded UI polish | code-complete |
| S7 | Calendar / Teams integration | **out of scope**, not implemented |
| S8 | Export (Markdown, PDF, DOCX, Confluence) | code-complete |

## New in the web build

| Piece | State |
| --- | --- |
| FastAPI shell, WebSocket transport | done, tested |
| Localhost hardening (host allowlist, token, origin) | done, tested |
| `/media` streaming with traversal guard | done, tested |
| Native capture via `AudioHelper` | done, verified with the real helper |
| Browser capture fallback (`MediaRecorder` → upload → ffmpeg) | done; server side verified live against a real Opus stream. `MediaRecorder` and the permission prompts themselves still need a human in a browser. |
| Overlay pop-up replacing the second webview | done, unit-tested; **not yet exercised in a real browser** |

## Known gaps

- **Browser-path smoke test, client half.** Everything from the upload POST
  onwards is verified against a live server. What no automated check can reach
  is `getUserMedia`/`getDisplayMedia` and their permission dialogs: someone has
  to click Record in Chrome with the helper removed, and tick "Share audio".
- **Summaries can outlive anonymisation.** See the open question above.
- **The Ollama path has no working model names.** The defaults now point at
  llama-swap ids; the in-app Ollama model picker still offers a `qwen3.5`
  catalogue that 404s in the Ollama registry. Anyone switching
  `llm_backend=ollama` has to supply real tags themselves.
- **ffmpeg is an undeclared dependency** of the browser path only. It fails
  loud with an install hint rather than leaving an unreadable `.webm`.
- **Features dropped with the desktop shell** — menu-bar indicator, global
  shortcuts, always-on-top overlay. See `docs/PORT.md` for the full list.

## The bundle (2026-08-27)

`make app` produces `dist/Stenopad.app` — 1.1 GB, one-dir, code and runtime
only. Verified against the built bundle, not the dev tree:

| Check | Result |
| --- | --- |
| Boots and serves | `Stenopad is running at http://127.0.0.1:8499/?t=…` |
| `probe_models` | `all_ok: true` — every ML dep survived freezing |
| `transcribe` (Whisper large-v3-turbo) | 20 words, verbatim |
| Own `llama-server` | spawned on 8899 when nothing answered the configured URL |
| `summarize` through it | correct 3-item minute |
| Shutdown | the child `llama-server` dies with the parent, no orphan |

Two defects the first build exposed, both fixed: three
`Path(__file__).parents[3]` walks resolved into the archive rather than the
bundle (SPA, capture helper, LLM binary), and `schema.sql` plus the built-in
templates were invisible to PyInstaller because they are read by path, never
imported.

**Not signed, not notarised.** Gatekeeper will quarantine this on any machine
that did not build it. That is the next thing this needs.

## The rebrand and the redesign (2026-08-27)

The app is now **Stenopad** — new name, new icon, no Liebherr house style. (It
shipped briefly as *Parley*; ADR-0008 records why that name did not survive.)
The UI
was rebuilt against `docs/DESIGN.md` rather than repainted: a permanent nav
rail with no top bar, hairline-divided sections instead of cards, warm-neutral
ink with one cobalt accent, mono for machine facts and a serif at 68ch for
transcripts and minutes.

Verified in a real browser (Playwright, against the built SPA served by the
backend — not the dev tree) at 1440px, 768px and 420px, in both themes, plus
the overlay at 380×260. What that pass found and fixed, none of which any test
or contrast calculation had caught:

| Defect | Cause |
| --- | --- |
| The record timer rendered at 12.6px instead of 31px | the `.mono` utility also sets `font-size: 0.9em`, and `global.css` loads last |
| Every route had a different left edge | five views re-padded on top of the shell's own padding |
| Every meeting showed `0:00` | the duration formatter had no seconds place, so anything under a minute read as zero |
| `_None._` reached the page literally | the inline markdown renderer handled `*em*` but not `_em_` |
| Settings could not select the shipped backend | the frontend type had two of the three backends; `openai_compat` — the actual default — was unreachable, and the form showed Ollama selected instead |

Three contrast bugs were found by hand-computed WCAG maths before any of that:
`--text-tertiary` measured 2.41:1 on paper and was in use as body text on 22
selectors; `--warn`/`--record`/`--ok` clear 3:1 as fills but none clears 4.5:1
as text on either ground. The token layer now carries a text-safe twin per
theme behind `--record-text` / `--warn-text` / `--ok-text`, and the grey ramp
was re-cut so all three levels are readable.

**The rename orphaned the library.** `platformdirs` keys the data directory off
the app name, so every existing install pointed at an empty folder — 53
meetings present on disk and invisible. `adopt_legacy_library()` bridges it
once, copies rather than moves, and never runs under `STENOPAD_DATA_DIR`. See
`docs/adr/0007`.

## Next

0. Sign and notarise the bundle — Gatekeeper quarantines it everywhere else.
1. `Overlay.tsx` opens in the `recording` state before any `audio:state` event
   arrives. In the real flow it is only ever opened from a live recording, so
   it is right by accident; opened directly it claims to be recording when it
   is not. Start neutral instead.
2. `AuditTable.tsx` is dead code — nothing imports it but its own test, and
   `Audit.tsx` carries a duplicate inline table. Two tables to keep in visual
   sync, one of which nobody renders.
3. Click Record in Chrome with `STENOPAD_AUDIO_BIN` pointed at nothing —
   the only half of the browser path a machine cannot check.
4. Decide whether the overlay pop-up is good enough or wants an in-page
   floating panel instead.
5. Dev-mode WebSocket: Vite serves the SPA from `localhost:1420`, which the
   origin allowlist rejects, so `pnpm dev` cannot talk to the backend at all.
   Verification had to run against the built bundle instead.
