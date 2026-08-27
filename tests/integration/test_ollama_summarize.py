"""Regression test for the Ollama chat-API + ``think: false`` fix.

Pinned by ``problems.md`` #18 and ``HANDOFF.md`` §0 — switching from
``/api/generate`` to ``/api/chat`` (and disabling thinking mode) was the
fix that turned "0 chars / 0 chunks" summaries into the full 3-section
output. This test exercises the live Ollama daemon end-to-end and would
have caught the bug on the next commit.

Gated on the ``OLLAMA_TEST_MODEL`` env var so CI (and developers without
Ollama installed) skip automatically. Run locally with::

    OLLAMA_TEST_MODEL=qwen3.5:4b uv run pytest \\
        tests/integration/test_ollama_summarize.py -v
"""

from __future__ import annotations

import asyncio
import os

import pytest

from stenopad.summarize.backend import GenerateParams
from stenopad.summarize.ollama import OllamaBackend

OLLAMA_TEST_MODEL = os.environ.get("OLLAMA_TEST_MODEL")
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")

# Small, inline transcript. Kept short on purpose — the regression was
# "empty stream regardless of input", so a few lines is enough to prove
# the chat-template path works. Do NOT import from /tmp or a fixture file.
FIXTURE_TRANSCRIPT = (
    "Alice: Welcome everyone. Today we need to decide on the database choice.\n"
    "Bob: I propose PostgreSQL — it has better JSON support than MySQL for our use case.\n"
    "Alice: Agreed. Bob, can you spike the migration script by Friday?\n"
    "Bob: Yes, I'll have a draft PR by Thursday evening.\n"
    "Alice: Great. Let's also schedule a review for next Monday.\n"
)

# Minimal structured prompt — exercises the chat-template path without
# importing handlers (whose module-load is heavy and unnecessary here).
PROMPT = (
    "Summarize the following meeting transcript into three sections: "
    "Decisions, Action Items, Open Questions. Use markdown headings.\n\n"
    "Transcript:\n"
    f"{FIXTURE_TRANSCRIPT}"
)


@pytest.mark.skipif(
    not OLLAMA_TEST_MODEL,
    reason="Set OLLAMA_TEST_MODEL=<ollama-model-id> to exercise the live daemon",
)
async def test_generate_stream_against_live_ollama() -> None:
    """generate_stream must emit non-empty content across multiple chunks.

    These are the two properties that failed before the fix:
    - len(out) > 0   (was 0 chars)
    - n_chunks > 1   (was 0 chunks)

    A working /api/chat + think:false call yields hundreds of tokens
    across dozens of chunks for a structured prompt.
    """
    assert OLLAMA_TEST_MODEL is not None  # narrowed by skipif
    backend = OllamaBackend(host=OLLAMA_HOST)
    params = GenerateParams(temperature=0.2, max_tokens=512, top_p=0.9)

    async def _consume_stream() -> list[str]:
        out: list[str] = []
        async for tok in backend.generate_stream(OLLAMA_TEST_MODEL, PROMPT, params):
            out.append(tok)
        return out

    try:
        # Cap the streaming call. The Ollama daemon can hang (see
        # problems.md) — without a wall-clock bound the test freezes
        # any pytest run that has OLLAMA_TEST_MODEL set.
        try:
            chunks = await asyncio.wait_for(_consume_stream(), timeout=60.0)
        except asyncio.TimeoutError:
            pytest.fail("Ollama stream did not complete within 60s — daemon may be hung")
        out_text = "".join(chunks)
        assert len(out_text) > 0, "Empty stream — /api/generate vs /api/chat regression?"
        assert len(chunks) > 1, f"Only {len(chunks)} chunks — streaming broken?"
    finally:
        await backend.close()
