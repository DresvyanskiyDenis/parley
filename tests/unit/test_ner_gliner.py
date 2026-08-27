from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import Any

import pytest

from stenopad.ner.gliner import Entity, GLiNERDetector, GLiNERMissingError


@pytest.fixture
def mock_gliner(monkeypatch: pytest.MonkeyPatch):
    """Inject fake gliner module."""

    class FakeGLiNER:
        def __init__(self, model_id: str):
            self.model_id = model_id

        def predict_entities(
            self, text: str, labels: list[str], threshold: float = 0.5
        ) -> list[dict[str, Any]]:
            if text.strip() == "":
                return []
            if "John Doe" in text:
                return [
                    {
                        "text": "John Doe",
                        "start": text.index("John Doe"),
                        "end": text.index("John Doe") + 8,
                        "label": "person",
                        "score": 0.95,
                    }
                ]
            if "ACME Corp" in text:
                return [
                    {
                        "text": "ACME Corp",
                        "start": text.index("ACME Corp"),
                        "end": text.index("ACME Corp") + 9,
                        "label": "organization",
                        "score": 0.88,
                    }
                ]
            return []

        @staticmethod
        def from_pretrained(model_id: str):
            return FakeGLiNER(model_id)

    fake_gliner_module = SimpleNamespace(GLiNER=FakeGLiNER)
    monkeypatch.setitem(sys.modules, "gliner", fake_gliner_module)
    return fake_gliner_module


@pytest.mark.asyncio
async def test_detect_persons_success(mock_gliner):
    """Test detecting person names."""
    detector = GLiNERDetector(model_id="urchade/gliner_multi-v2.1", threshold=0.5)

    entities = await detector.detect_persons("Hello, I am John Doe.")

    assert len(entities) == 1
    assert entities[0].text == "John Doe"
    assert entities[0].label == "person"
    assert entities[0].score == 0.95
    assert entities[0].start_char == 12
    assert entities[0].end_char == 20


@pytest.mark.asyncio
async def test_detect_persons_empty_input(mock_gliner):
    """Test empty input returns empty list."""
    detector = GLiNERDetector(model_id="test-model")

    entities = await detector.detect_persons("")
    assert entities == []

    entities = await detector.detect_persons("   ")
    assert entities == []


@pytest.mark.asyncio
async def test_detect_persons_no_matches(mock_gliner):
    """Test text with no person entities."""
    detector = GLiNERDetector(model_id="test-model")

    entities = await detector.detect_persons("The weather is nice today.")
    assert entities == []


@pytest.mark.asyncio
async def test_detect_persons_filters_non_person(mock_gliner):
    """Test that non-person entities are filtered out."""
    detector = GLiNERDetector(model_id="test-model")

    entities = await detector.detect_persons("ACME Corp is a company.")
    # FakeGLiNER returns organization, should be filtered
    assert entities == []


@pytest.mark.asyncio
async def test_detector_threshold():
    """Test threshold parameter is stored."""
    detector = GLiNERDetector(model_id="test-model", threshold=0.8)
    assert detector._threshold == 0.8


@pytest.mark.asyncio
async def test_detector_caching(mock_gliner):
    """Test that runtime is loaded once and cached."""

    class LoadCountGLiNER:
        load_count = 0

        def __init__(self, model_id: str):
            LoadCountGLiNER.load_count += 1
            self.model_id = model_id

        def predict_entities(self, text: str, labels: list[str], threshold: float = 0.5):
            return []

        @staticmethod
        def from_pretrained(model_id: str):
            return LoadCountGLiNER(model_id)

    fake_gliner_module = SimpleNamespace(GLiNER=LoadCountGLiNER)
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setitem(sys.modules, "gliner", fake_gliner_module)

    detector = GLiNERDetector(model_id="test-model")

    await detector.detect_persons("Test one")
    assert LoadCountGLiNER.load_count == 1

    await detector.detect_persons("Test two")
    assert LoadCountGLiNER.load_count == 1  # Should not reload


class _BlockGlinerFinder:
    """sys.meta_path finder that simulates `gliner` being uninstalled.

    Popping from sys.modules alone isn't enough when gliner is on disk —
    the next import re-loads it and falls through to a real HF download
    which 404s on 'test-model'. Inserting a finder ahead of the disk-based
    ones makes import raise ModuleNotFoundError, matching real uninstall.
    """

    def find_spec(self, name: str, path: Any = None, target: Any = None) -> None:
        if name == "gliner" or name.startswith("gliner."):
            raise ModuleNotFoundError(f"No module named {name!r}")
        return None


@pytest.mark.asyncio
async def test_ensure_runtime_import_error():
    """Test GLiNERMissingError when gliner is not installed."""
    saved = sys.modules.pop("gliner", None)
    purged = {k: sys.modules.pop(k) for k in list(sys.modules) if k.startswith("gliner.")}
    finder = _BlockGlinerFinder()
    sys.meta_path.insert(0, finder)
    try:
        detector = GLiNERDetector(model_id="test-model")

        with pytest.raises(GLiNERMissingError, match="gliner not installed"):
            await detector.detect_persons("test")
    finally:
        try:
            sys.meta_path.remove(finder)
        except ValueError:
            pass
        if saved is not None:
            sys.modules["gliner"] = saved
        sys.modules.update(purged)


@pytest.mark.asyncio
async def test_labels_constant():
    """Test LABELS constant."""
    assert GLiNERDetector.LABELS == ["person", "organization", "location"]


@pytest.mark.asyncio
async def test_entity_model():
    """Test Entity model structure."""
    entity = Entity(text="John", start_char=0, end_char=4, label="person", score=0.9)

    assert entity.text == "John"
    assert entity.start_char == 0
    assert entity.end_char == 4
    assert entity.label == "person"
    assert entity.score == 0.9


@pytest.mark.asyncio
async def test_entity_default_score():
    """Test Entity default score."""
    entity = Entity(text="John", start_char=0, end_char=4, label="person")
    assert entity.score == 1.0


@pytest.mark.asyncio
async def test_detect_persons_case_insensitive_label(mock_gliner):
    """Test that label matching is case-insensitive."""

    class CaseTestGLiNER:
        def predict_entities(self, text: str, labels: list[str], threshold: float = 0.5):
            return [
                {"text": "Alice", "start": 0, "end": 5, "label": "PERSON", "score": 0.9},
                {"text": "Bob", "start": 6, "end": 9, "label": "Person", "score": 0.85},
            ]

        @staticmethod
        def from_pretrained(model_id: str):
            return CaseTestGLiNER()

    fake_gliner_module = SimpleNamespace(GLiNER=CaseTestGLiNER)
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setitem(sys.modules, "gliner", fake_gliner_module)

    detector = GLiNERDetector(model_id="test-model")
    entities = await detector.detect_persons("Alice Bob")

    assert len(entities) == 2
    assert entities[0].label == "person"
    assert entities[1].label == "person"
