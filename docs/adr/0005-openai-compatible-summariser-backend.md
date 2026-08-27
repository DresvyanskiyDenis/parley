# ADR 0005 — Summarise through an OpenAI-compatible server

**Status:** accepted · 2026-08-27

## Context

The ported engine shipped two summariser backends: Ollama (`/api/chat`) and
`mlx_lm`. Neither fits the machine this runs on.

- **Ollama** was installed but its daemon was down, `~/.ollama` was empty, and
  the shipped defaults `qwen3.5:9b` / `qwen3.5:27b` do not exist in the Ollama
  registry — `registry.ollama.ai` 404s on that name. The one pull attempted
  also failed outright. Denis's own infrastructure notes say plainly that
  Ollama is "not used for local serving on this Mac".
- **`mlx_lm`** was abandoned on this machine after repeated kernel panics; no
  MLX model files remain on disk.

What actually serves models here is **llama-swap on `127.0.0.1:8888`** — a
LaunchAgent fronting a fleet of GGUFs behind an OpenAI-compatible `/v1`, with
on-demand swapping and a `fleet` group that keeps exactly one 30B-class model
resident inside the 36 GB ceiling.

## Decision

Add a third backend, `openai_compat`, speaking `/v1/chat/completions` with SSE
streaming. It is not llama-swap-specific: llama.cpp's `llama-server`, Unsloth
Studio, and vLLM all expose the same surface. Configured by
`STENOPAD_LLM_BACKEND=openai_compat` and `STENOPAD_OPENAI_BASE_URL`.

## Alternatives rejected

- **Fix the Ollama defaults and keep Ollama.** Adds a second model daemon
  holding 20 GB beside a serving layer that already works, on a machine with
  36 GB total. The fleet group exists precisely to stop two big models being
  resident at once; a separate Ollama defeats it.
- **Use `mlx_lm`.** Already wired and needs no daemon, which made it tempting —
  but it is the configuration that panicked this machine's kernel.
- **Point the existing Ollama backend at llama-swap's `/v1`.** Ollama's backend
  speaks `/api/chat` and parses Ollama's line-delimited JSON, not SSE. It would
  be a rewrite wearing the wrong name.

## Consequences

- The in-app Ollama model picker and pull UI (`ollama_list_models`,
  `ollama_pull`) do nothing for this backend — llama-swap has no pull API; you
  edit its YAML. That surface stays Ollama-only.
- The first request after a swap pays the model load; the client timeout is
  900 s for that reason. Observed: 41 s for a cold 35B, ~1 s once resident.
- Thinking models stream `reasoning_content` and can produce zero content
  under a token cap. The backend counts those chunks and raises rather than
  returning an empty summary — this fired on the first real run, against
  Nanbeige-3B.
- Model choice is now the operator's. Both `default_small_model` and
  `default_large_model` ship as `unsloth/Qwen3.5-4B-MTP-GGUF` — deliberately
  the same model, because the fleet swaps exclusively and a small/large split
  would force a reload between two steps of one meeting. Ornith-1.0-35B writes
  better prose and was the first default; it was dropped because it holds
  22 GB resident against Qwen3.5-4B's 3.7 GB, most of it KV cache rather than
  weights. Switch back when a meeting is worth the memory.
- **Not every model in the fleet is reachable.** Entries llama-swap runs
  through Unsloth Studio sit behind Studio's own auth — `/v1/models` lists
  them, but a chat request without a key returns
  `{"error":{"type":"authentication_error"}}`. The models started by
  `llama-server` directly need no key. Both Ornith and Qwen3.5-4B are among
  those, which is part of why either can be the default.
