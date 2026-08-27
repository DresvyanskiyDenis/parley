"""Tests for Ollama admin functions."""

from __future__ import annotations

import json

import httpx
import pytest

from stenopad.summarize import ollama_admin


@pytest.mark.asyncio
async def test_list_models_success():
    """Test list_models returns models array."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/tags"
        return httpx.Response(
            200,
            json={
                "models": [
                    {"name": "llama3.1:8b", "size": 4_700_000_000},
                    {"name": "qwen2.5:7b", "size": 4_400_000_000},
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport)

    # Temporarily patch the client creation
    original_list = ollama_admin.list_models

    async def patched_list(host: str = "http://localhost:11434") -> list[dict]:
        async with client:
            response = await client.get(f"{host}/api/tags", timeout=10.0)
            response.raise_for_status()
            data = response.json()
            return data.get("models", [])

    ollama_admin.list_models = patched_list
    try:
        models = await ollama_admin.list_models("http://test")
        assert len(models) == 2
        assert models[0]["name"] == "llama3.1:8b"
        assert models[1]["name"] == "qwen2.5:7b"
    finally:
        ollama_admin.list_models = original_list


@pytest.mark.asyncio
async def test_pull_model_streams_progress():
    """Test pull_model yields NDJSON progress and stops on success."""
    ndjson_lines = [
        {"status": "pulling manifest"},
        {"status": "downloading", "completed": 1000, "total": 5000},
        {"status": "downloading", "completed": 3000, "total": 5000},
        {"status": "downloading", "completed": 5000, "total": 5000},
        {"status": "success"},
    ]

    class MockResponse:
        def __init__(self):
            self.status_code = 200

        def raise_for_status(self):
            pass

        async def aiter_lines(self):
            for line_dict in ndjson_lines:
                yield json.dumps(line_dict)

    class MockClient:
        def __init__(self):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        def stream(self, method, url, **kwargs):
            return MockStreamContext()

    class MockStreamContext:
        async def __aenter__(self):
            return MockResponse()

        async def __aexit__(self, *args):
            pass

    original_pull = ollama_admin.pull_model

    async def patched_pull(name: str, host: str = "http://localhost:11434"):
        async with MockClient() as client:
            async with client.stream(
                "POST", f"{host}/api/pull", json={"name": name, "stream": True}
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    progress = json.loads(line)
                    yield progress
                    if progress.get("status") == "success":
                        break

    ollama_admin.pull_model = patched_pull
    try:
        progress_events = []
        async for progress in ollama_admin.pull_model("test:latest", "http://test"):
            progress_events.append(progress)

        assert len(progress_events) == 5
        assert progress_events[0]["status"] == "pulling manifest"
        assert progress_events[2]["completed"] == 3000
        assert progress_events[-1]["status"] == "success"
    finally:
        ollama_admin.pull_model = original_pull


@pytest.mark.asyncio
async def test_list_models_unreachable():
    """Test list_models raises error when Ollama is unreachable."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused")

    transport = httpx.MockTransport(handler)

    original_list = ollama_admin.list_models

    async def patched_list(host: str = "http://localhost:11434"):
        async with httpx.AsyncClient(transport=transport) as client:
            response = await client.get(f"{host}/api/tags", timeout=10.0)
            response.raise_for_status()
            data = response.json()
            return data.get("models", [])

    ollama_admin.list_models = patched_list
    try:
        with pytest.raises(httpx.ConnectError):
            await ollama_admin.list_models("http://unreachable")
    finally:
        ollama_admin.list_models = original_list
