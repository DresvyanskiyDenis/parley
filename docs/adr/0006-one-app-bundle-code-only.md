# ADR 0006 — One `.app` bundle, code only, weights on first run

**Status:** accepted · 2026-08-27

## Context

ADR 0001 chose a web app precisely to be rid of packaging: no PyInstaller spec,
no DMG, no codesigning identity, no notarisation wait. `make install && make
web` was the whole distribution story.

That story only works for someone who has `uv`, `pnpm`, a checkout, and the
patience to run `make install-ml` and wait for five gigabytes of wheels. For
anyone else there is nothing to double-click. Shipping to colleagues means
shipping a bundle, so this ADR reverses the packaging half of 0001 and keeps
everything else: the app is still a FastAPI server the browser talks to, still
localhost-only, still no Rust.

## Decision

**One-dir `.app`, not one-file.** A one-file build unpacks its whole archive
into a temporary directory on every launch; at 1.4 GB of torch and mlx that is
a minute of copying before the first pixel, forever. One-dir pays that cost
once, at install. Result: 1.0 GB, boots in seconds.

**Code and runtime in the bundle; weights outside it.** The bundle carries
Python, torch, mlx, the SPA, the Swift capture helper and `llama-server` with
its dylibs. It carries no model weights. Those are 5.5 GB, they change
independently of the code, macOS would verify every byte of them at each
launch, and a second copy of the app would double them on disk. Instead the
existing `prefetch_model` protocol downloads them into the user's **default
HuggingFace cache** behind the "Download all models" button in Settings, which
already existed for the ML models and gained an `llm` kind for the GGUF.

**The app supervises its own LLM server.** The dev machine has llama-swap on
`:8888`; nothing else does, so a bundle hard-wired to that address is a
summarise button that fails everywhere but here. `LlamaServer` probes the
configured URL first and only starts its own `llama-server` on port 8899 if
nothing answers — starting a second one next to an existing server would hold a
second copy of the weights in RAM for no reason.

## Consequences

- `resource_root()` replaces three separate `Path(__file__).parents[3]` walks.
  Inside a frozen build `__file__` points into the archive, so every one of
  those resolved to nonsense — the SPA, the capture helper and the LLM binary
  would all have been "missing" in the bundle and nowhere else.
- Package data is invisible to PyInstaller's dependency graph. `schema.sql` and
  the two built-in templates are read by path, never imported, so they need an
  explicit `collect_data_files`. This failed on the first build attempt exactly
  that way: `FileNotFoundError: .../storage/schema.sql`.
- `probe_models` earns its keep. It reports `all_ok: true` against the built
  bundle, which is the only cheap way to know that `--collect-all` actually got
  every transitive dependency of torch, mlx, pyannote, gliner and onnxruntime.
- `llama-server` links its ggml dylibs through `@loader_path`, so the whole
  `build/bin` directory travels together. `make llama` vendors it into
  `native/llama.cpp/`; it is gitignored, being 52 MB of somebody's local build.
- **Unsigned and un-notarised.** Gatekeeper will quarantine this on any machine
  that did not build it. That is the cost 0001 was avoiding, and it is now
  real; a signing identity is the next thing this needs, not an optional
  polish.
- A machine with no weights and no network still boots. Recording works,
  transcription reports a missing model, and the LLM supervisor records
  `source="unavailable"` with the reason rather than refusing to start.
