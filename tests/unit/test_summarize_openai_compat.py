"""The OpenAI-compatible backend: llama.cpp, llama-swap, Unsloth Studio, vLLM."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from stenopad.summarize.backend import GenerateParams, SummarizerError, SummarizerModelMissing
from stenopad.summarize.openai_compat import OpenAICompatBackend


def _sse(*chunks: str) -> bytes:
    return "".join(f"data: {c}\n\n" for c in chunks).encode()


class MockTransport(httpx.AsyncBaseTransport):
    def __init__(self, responses: dict[str, Any]) -> None:
        self._responses = responses

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        spec = self._responses.get(f"{request.method}:{request.url.path}")
        if spec is None:
            return httpx.Response(status_code=404, json={"error": "Not Found"})
        if isinstance(spec, Exception):
            raise spec
        return httpx.Response(**spec)


def _backend(responses: dict[str, Any]) -> OpenAICompatBackend:
    backend = OpenAICompatBackend(host="http://x/v1")
    backend._client = httpx.AsyncClient(transport=MockTransport(responses))
    return backend


@pytest.mark.asyncio
async def test_list_models_reads_the_openai_envelope() -> None:
    backend = _backend(
        {"GET:/v1/models": {"status_code": 200, "json": {"data": [{"id": "a"}, {"id": "b"}]}}}
    )
    assert [m.id for m in await backend.list_models()] == ["a", "b"]


@pytest.mark.asyncio
async def test_generate_stream_concatenates_content_deltas() -> None:
    backend = _backend(
        {
            "POST:/v1/chat/completions": {
                "status_code": 200,
                "content": _sse(
                    '{"choices":[{"delta":{"content":"Hel"}}]}',
                    '{"choices":[{"delta":{"content":"lo"}}]}',
                    "[DONE]",
                ),
            }
        }
    )
    out = [t async for t in backend.generate_stream("m", "p", GenerateParams())]
    assert "".join(out) == "Hello"


@pytest.mark.asyncio
async def test_a_reasoning_only_stream_fails_loud() -> None:
    """A thinking model that never emits content would otherwise hand the user
    an empty summary with no explanation of why."""
    backend = _backend(
        {
            "POST:/v1/chat/completions": {
                "status_code": 200,
                "content": _sse(
                    '{"choices":[{"delta":{"reasoning_content":"hmm"}}]}',
                    "[DONE]",
                ),
            }
        }
    )
    with pytest.raises(SummarizerError, match="chain-of-thought"):
        [t async for t in backend.generate_stream("m", "p", GenerateParams())]


@pytest.mark.asyncio
async def test_an_unknown_model_is_reported_as_missing() -> None:
    backend = _backend({"POST:/v1/chat/completions": {"status_code": 404, "text": "no such model"}})
    with pytest.raises(SummarizerModelMissing):
        [t async for t in backend.generate_stream("nope", "p", GenerateParams())]


@pytest.mark.asyncio
async def test_an_unreachable_server_says_so() -> None:
    backend = _backend({"GET:/v1/models": httpx.ConnectError("refused")})
    with pytest.raises(SummarizerError, match="Cannot reach|Failed to list"):
        await backend.list_models()


@pytest.mark.asyncio
async def test_malformed_sse_lines_are_skipped_not_fatal() -> None:
    backend = _backend(
        {
            "POST:/v1/chat/completions": {
                "status_code": 200,
                "content": _sse(
                    "{not json",
                    '{"choices":[]}',
                    '{"choices":[{"delta":{"content":"ok"}}]}',
                    "[DONE]",
                ),
            }
        }
    )
    out = [t async for t in backend.generate_stream("m", "p", GenerateParams())]
    assert "".join(out) == "ok"
