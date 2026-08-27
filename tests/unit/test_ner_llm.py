from __future__ import annotations

import json

import pytest

from stenopad.ner.llm_ner import LLMVerifier
from stenopad.summarize.backend import GenerateParams
from stenopad.summarize.mock import MockBackend


class FakeBackend(MockBackend):
    """Fake backend for testing LLM verifier."""

    def __init__(self, response: str):
        super().__init__()
        self._response = response

    async def generate(self, model_id: str, prompt: str, params: GenerateParams) -> str:
        return self._response


@pytest.mark.asyncio
async def test_find_missed_names_success():
    """Test verifier returns additional names."""
    response = json.dumps([{"name": "Alice"}, {"name": "Bob"}])
    backend = FakeBackend(response)
    verifier = LLMVerifier(backend, model_id="test-model")

    result = await verifier.find_missed_names("Meeting with Alice and Bob.", set())

    assert result == ["Alice", "Bob"]


@pytest.mark.asyncio
async def test_find_missed_names_filters_known():
    """Test verifier filters out already-known names."""
    response = json.dumps([{"name": "Alice"}, {"name": "Bob"}, {"name": "Charlie"}])
    backend = FakeBackend(response)
    verifier = LLMVerifier(backend, model_id="test-model")

    result = await verifier.find_missed_names(
        "Meeting with Alice, Bob, and Charlie.", {"Alice", "Charlie"}
    )

    assert result == ["Bob"]


@pytest.mark.asyncio
async def test_find_missed_names_empty_input():
    """Test verifier with empty input returns empty list."""
    backend = FakeBackend("[]")
    verifier = LLMVerifier(backend, model_id="test-model")

    result = await verifier.find_missed_names("", set())
    assert result == []

    result = await verifier.find_missed_names("   ", set())
    assert result == []


@pytest.mark.asyncio
async def test_find_missed_names_empty_response():
    """Test verifier when LLM returns empty list."""
    backend = FakeBackend("[]")
    verifier = LLMVerifier(backend, model_id="test-model")

    result = await verifier.find_missed_names("The weather is nice.", set())
    assert result == []


@pytest.mark.asyncio
async def test_find_missed_names_malformed_json():
    """Test verifier handles malformed JSON gracefully."""
    backend = FakeBackend("NOT_JSON")
    verifier = LLMVerifier(backend, model_id="test-model")

    result = await verifier.find_missed_names("Meeting with Alice.", set())
    assert result == []


@pytest.mark.asyncio
async def test_find_missed_names_non_list_response():
    """Test verifier handles non-list JSON response."""
    backend = FakeBackend('{"error": "something went wrong"}')
    verifier = LLMVerifier(backend, model_id="test-model")

    result = await verifier.find_missed_names("Test text.", set())
    assert result == []


@pytest.mark.asyncio
async def test_find_missed_names_missing_name_field():
    """Test verifier handles items without 'name' field."""
    response = json.dumps([{"name": "Alice"}, {"label": "person"}, {"name": "Bob"}])
    backend = FakeBackend(response)
    verifier = LLMVerifier(backend, model_id="test-model")

    result = await verifier.find_missed_names("Test text.", set())
    assert result == ["Alice", "Bob"]


@pytest.mark.asyncio
async def test_find_missed_names_empty_name():
    """Test verifier filters out empty names."""
    response = json.dumps([{"name": "Alice"}, {"name": ""}, {"name": "Bob"}])
    backend = FakeBackend(response)
    verifier = LLMVerifier(backend, model_id="test-model")

    result = await verifier.find_missed_names("Test text.", set())
    assert result == ["Alice", "Bob"]


@pytest.mark.asyncio
async def test_find_missed_names_whitespace_name():
    """Test verifier filters out whitespace-only names."""
    response = json.dumps([{"name": "Alice"}, {"name": "   "}, {"name": "Bob"}])
    backend = FakeBackend(response)
    verifier = LLMVerifier(backend, model_id="test-model")

    result = await verifier.find_missed_names("Test text.", set())
    assert result == ["Alice", "Bob"]


@pytest.mark.asyncio
async def test_find_missed_names_prompt_format():
    """Test that known_names are formatted correctly in prompt."""

    class InspectBackend(MockBackend):
        def __init__(self):
            super().__init__()
            self.last_prompt: str = ""

        async def generate(self, model_id: str, prompt: str, params: GenerateParams) -> str:
            self.last_prompt = prompt
            return "[]"

    backend = InspectBackend()
    verifier = LLMVerifier(backend, model_id="test-model")

    await verifier.find_missed_names("Test text.", {"Alice", "Bob"})

    assert "Alice" in backend.last_prompt or "Bob" in backend.last_prompt
    assert "Test text." in backend.last_prompt


@pytest.mark.asyncio
async def test_find_missed_names_no_known_names():
    """Test prompt formatting when no known names."""

    class InspectBackend(MockBackend):
        def __init__(self):
            super().__init__()
            self.last_prompt: str = ""

        async def generate(self, model_id: str, prompt: str, params: GenerateParams) -> str:
            self.last_prompt = prompt
            return "[]"

    backend = InspectBackend()
    verifier = LLMVerifier(backend, model_id="test-model")

    await verifier.find_missed_names("Test text.", set())

    assert "(none)" in backend.last_prompt


@pytest.mark.asyncio
async def test_find_missed_names_params():
    """Test that GenerateParams are set correctly."""

    class InspectBackend(MockBackend):
        def __init__(self):
            super().__init__()
            self.last_params: GenerateParams | None = None

        async def generate(self, model_id: str, prompt: str, params: GenerateParams) -> str:
            self.last_params = params
            return "[]"

    backend = InspectBackend()
    verifier = LLMVerifier(backend, model_id="test-model")

    await verifier.find_missed_names("Test text.", set())

    assert backend.last_params is not None
    assert backend.last_params.temperature == 0.7
    assert backend.last_params.max_tokens == 512


@pytest.mark.asyncio
async def test_find_missed_names_strips_whitespace():
    """Test that returned names are stripped of whitespace."""
    response = json.dumps([{"name": "  Alice  "}, {"name": "Bob\n"}])
    backend = FakeBackend(response)
    verifier = LLMVerifier(backend, model_id="test-model")

    result = await verifier.find_missed_names("Test text.", set())
    assert result == ["Alice", "Bob"]


@pytest.mark.asyncio
async def test_find_missed_names_non_string_name():
    """Test verifier handles non-string name values."""
    response = json.dumps([{"name": 123}, {"name": "Alice"}])
    backend = FakeBackend(response)
    verifier = LLMVerifier(backend, model_id="test-model")

    result = await verifier.find_missed_names("Test text.", set())
    assert "Alice" in result
