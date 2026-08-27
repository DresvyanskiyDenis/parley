from __future__ import annotations

import pytest

from stenopad.summarize import GenerateParams, MockBackend, OllamaBackend, get_backend


@pytest.mark.asyncio
async def test_mock_backend_generate_stream():
    backend = MockBackend()
    params = GenerateParams()

    tokens = []
    async for token in backend.generate_stream("mock-small", "test prompt", params):
        tokens.append(token)

    assert len(tokens) == 5
    assert "".join(tokens) == "Mock summary of meeting."


@pytest.mark.asyncio
async def test_mock_backend_generate():
    backend = MockBackend()
    params = GenerateParams()

    result = await backend.generate("mock-small", "test prompt", params)
    assert result == "Mock summary of meeting."


def test_get_backend_mock():
    backend = get_backend("mock")
    assert isinstance(backend, MockBackend)
    assert backend.name == "mock"


def test_get_backend_ollama():
    backend = get_backend("ollama", host="http://fake-host:1234")
    assert isinstance(backend, OllamaBackend)
    assert backend.name == "ollama"
    assert backend.host == "http://fake-host:1234"


def test_get_backend_unknown():
    with pytest.raises(ValueError, match="unknown summarizer backend"):
        get_backend("bogus")


@pytest.mark.asyncio
async def test_mock_backend_list_models():
    backend = MockBackend()
    models = await backend.list_models()

    assert len(models) == 2
    assert models[0].id == "mock-small"
    assert models[1].id == "mock-large"
    assert models[0].size_gb == 1.0
    assert models[1].size_gb == 10.0
