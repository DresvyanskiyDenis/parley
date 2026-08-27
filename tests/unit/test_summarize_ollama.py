from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest

from stenopad.summarize.backend import GenerateParams
from stenopad.summarize.ollama import OllamaBackend, SummarizerError, SummarizerModelMissing


class MockTransport(httpx.AsyncBaseTransport):
    """Mock httpx transport for offline testing."""

    def __init__(self, responses: dict[str, Any]) -> None:
        self._responses = responses

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        key = f"{request.method}:{request.url.path}"
        if key not in self._responses:
            return httpx.Response(status_code=404, json={"error": "Not Found"})
        response_spec = self._responses[key]
        if isinstance(response_spec, Exception):
            raise response_spec
        return httpx.Response(**response_spec)


@pytest.mark.asyncio
async def test_list_models_success():
    transport = MockTransport(
        {
            "GET:/api/tags": {
                "status_code": 200,
                "json": {
                    "models": [
                        {"name": "llama3.2:3b", "size": 2048000000},
                        {"name": "qwen2.5:7b", "size": 4608000000},
                    ]
                },
            }
        }
    )
    backend = OllamaBackend()
    backend._client = httpx.AsyncClient(transport=transport)

    models = await backend.list_models()

    assert len(models) == 2
    assert models[0].id == "llama3.2:3b"
    assert models[0].name == "llama3.2:3b"
    assert models[0].size_gb is not None
    assert models[0].size_gb > 1.5
    assert models[1].id == "qwen2.5:7b"


@pytest.mark.asyncio
async def test_list_models_http_404():
    transport = MockTransport(
        {"GET:/api/tags": {"status_code": 404, "json": {"error": "Not Found"}}}
    )
    backend = OllamaBackend()
    backend._client = httpx.AsyncClient(transport=transport)

    with pytest.raises(SummarizerError, match="Failed to list Ollama models"):
        await backend.list_models()


@pytest.mark.asyncio
async def test_list_models_empty():
    transport = MockTransport({"GET:/api/tags": {"status_code": 200, "json": {"models": []}}})
    backend = OllamaBackend()
    backend._client = httpx.AsyncClient(transport=transport)

    models = await backend.list_models()
    assert models == []


@pytest.mark.asyncio
async def test_generate_stream_success():
    """Test streaming generation with multi-chunk NDJSON."""
    lines = [
        '{"message": {"content": "Hello"}, "done": false}\n',
        '{"message": {"content": " world"}, "done": false}\n',
        '{"message": {"content": "!"}, "done": true}\n',
    ]

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            pass

        async def aiter_lines(self):
            for line in lines:
                yield line

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

    class FakeClient:
        def stream(self, method, url, **kwargs):
            return FakeResponse()

    backend = OllamaBackend()
    backend._client = FakeClient()

    params = GenerateParams(temperature=0.7, max_tokens=100)
    tokens = []
    async for token in backend.generate_stream("test-model", "test prompt", params):
        tokens.append(token)

    assert tokens == ["Hello", " world", "!"]


@pytest.mark.asyncio
async def test_generate_stream_model_404():
    """Test 404 model not found in streaming mode."""

    class FakeResponse:
        status_code = 404

        def raise_for_status(self):
            req = httpx.Request("POST", "http://test")
            raise httpx.HTTPStatusError("404", request=req, response=self)

        async def aiter_lines(self):
            yield ""

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

    class FakeClient:
        def stream(self, method, url, **kwargs):
            return FakeResponse()

    backend = OllamaBackend()
    backend._client = FakeClient()

    params = GenerateParams()
    with pytest.raises(SummarizerModelMissing, match="not found"):
        async for _ in backend.generate_stream("missing-model", "prompt", params):
            pass


@pytest.mark.asyncio
async def test_generate_stream_server_error():
    """Test mid-stream 500 error."""

    class FakeResponse:
        status_code = 500

        def raise_for_status(self):
            req = httpx.Request("POST", "http://test")
            raise httpx.HTTPStatusError("500", request=req, response=self)

        async def aiter_lines(self):
            yield ""

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

    class FakeClient:
        def stream(self, method, url, **kwargs):
            return FakeResponse()

    backend = OllamaBackend()
    backend._client = FakeClient()

    params = GenerateParams()
    with pytest.raises(SummarizerError, match="Ollama HTTP error"):
        async for _ in backend.generate_stream("test", "prompt", params):
            pass


@pytest.mark.asyncio
async def test_generate_stream_empty_body():
    """Test empty response body yields nothing."""

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            pass

        async def aiter_lines(self):
            return
            yield  # type: ignore

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

    class FakeClient:
        def stream(self, method, url, **kwargs):
            return FakeResponse()

    backend = OllamaBackend()
    backend._client = FakeClient()

    params = GenerateParams()
    tokens = []
    async for token in backend.generate_stream("test", "prompt", params):
        tokens.append(token)

    assert tokens == []


@pytest.mark.asyncio
async def test_generate_stream_malformed_json():
    """Test malformed JSON line is skipped."""
    lines = [
        '{"message": {"content": "Good"}, "done": false}\n',
        "MALFORMED_JSON\n",
        '{"message": {"content": " line"}, "done": true}\n',
    ]

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            pass

        async def aiter_lines(self):
            for line in lines:
                yield line

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

    class FakeClient:
        def stream(self, method, url, **kwargs):
            return FakeResponse()

    backend = OllamaBackend()
    backend._client = FakeClient()

    params = GenerateParams()
    tokens = []
    async for token in backend.generate_stream("test", "prompt", params):
        tokens.append(token)

    assert tokens == ["Good", " line"]


@pytest.mark.asyncio
async def test_generate_stream_error_in_chunk():
    """Test error field in JSON chunk raises SummarizerError."""
    lines = ['{"error": "Something went wrong"}\n']

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            pass

        async def aiter_lines(self):
            for line in lines:
                yield line

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

    class FakeClient:
        def stream(self, method, url, **kwargs):
            return FakeResponse()

    backend = OllamaBackend()
    backend._client = FakeClient()

    params = GenerateParams()
    with pytest.raises(SummarizerError, match="Ollama error"):
        async for _ in backend.generate_stream("test", "prompt", params):
            pass


@pytest.mark.asyncio
async def test_generate_stream_error_not_found_in_chunk():
    """Test 'not found' error string in chunk raises SummarizerModelMissing."""
    lines = ['{"error": "model not found"}\n']

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            pass

        async def aiter_lines(self):
            for line in lines:
                yield line

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

    class FakeClient:
        def stream(self, method, url, **kwargs):
            return FakeResponse()

    backend = OllamaBackend()
    backend._client = FakeClient()

    params = GenerateParams()
    with pytest.raises(SummarizerModelMissing, match="not found"):
        async for _ in backend.generate_stream("test", "prompt", params):
            pass


@pytest.mark.asyncio
async def test_generate_stream_timeout():
    """Test timeout propagates."""

    class FakeClient:
        def stream(self, method, url, **kwargs):
            raise httpx.TimeoutException("Timeout")

    backend = OllamaBackend()
    backend._client = FakeClient()

    params = GenerateParams()
    with pytest.raises(SummarizerError, match="connection error"):
        async for _ in backend.generate_stream("test", "prompt", params):
            pass


@pytest.mark.asyncio
async def test_close():
    """Test close releases client."""
    backend = OllamaBackend()
    backend._client = AsyncMock()

    await backend.close()
    assert backend._client is None


@pytest.mark.asyncio
async def test_backend_name():
    backend = OllamaBackend()
    assert backend.name == "ollama"


@pytest.mark.asyncio
async def test_generate_with_stop_sequence():
    """Test that stop sequences are passed through."""
    lines = ['{"response": "text", "done": true}\n']
    captured_payload = {}

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            pass

        async def aiter_lines(self):
            for line in lines:
                yield line

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

    class FakeClient:
        def stream(self, method, url, **kwargs):
            captured_payload.update(kwargs.get("json", {}))
            return FakeResponse()

    backend = OllamaBackend()
    backend._client = FakeClient()

    params = GenerateParams(stop=["END", "STOP"])
    tokens = []
    async for token in backend.generate_stream("test", "prompt", params):
        tokens.append(token)

    # Verify stop was passed in the payload
    assert "options" in captured_payload
    assert captured_payload["options"]["stop"] == ["END", "STOP"]
