from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import Any

import pytest

from stenopad.summarize.backend import GenerateParams
from stenopad.summarize.mlx_lm import MLXLMBackend, SummarizerError, SummarizerModelMissing


class _BlockMlxLmFinder:
    """sys.meta_path finder that pretends mlx_lm doesn't exist on disk.

    monkeypatch.delitem(sys.modules, "mlx_lm") alone is insufficient when
    mlx_lm is installed in the venv — the very next `import mlx_lm` re-imports
    from disk. This finder claims responsibility for the name and raises
    ModuleNotFoundError, which matches `pip uninstall mlx_lm` behavior.
    """

    def find_spec(self, name: str, path: Any = None, target: Any = None) -> None:
        if name == "mlx_lm" or name.startswith("mlx_lm."):
            raise ModuleNotFoundError(f"No module named {name!r}")
        return None


@pytest.fixture
def mlx_lm_uninstalled(monkeypatch: pytest.MonkeyPatch):
    """Simulate mlx_lm being completely uninstalled."""
    monkeypatch.delitem(sys.modules, "mlx_lm", raising=False)
    for name in [k for k in sys.modules if k.startswith("mlx_lm.")]:
        monkeypatch.delitem(sys.modules, name, raising=False)
    finder = _BlockMlxLmFinder()
    sys.meta_path.insert(0, finder)
    yield
    try:
        sys.meta_path.remove(finder)
    except ValueError:
        pass


@pytest.fixture
def mock_mlx_lm(monkeypatch: pytest.MonkeyPatch):
    """Inject fake mlx_lm module before import."""

    def _generate(model: str, prompt: str, **kwargs: Any):
        """Fake streaming generator."""
        tokens = ["Token", " one", " two"]
        for tok in tokens:
            yield tok

    fake_mlx = SimpleNamespace(generate=_generate)
    monkeypatch.setitem(sys.modules, "mlx_lm", fake_mlx)
    return fake_mlx


@pytest.mark.asyncio
async def test_list_models_success(mock_mlx_lm):
    backend = MLXLMBackend()
    models = await backend.list_models()

    assert len(models) == 2
    assert models[0].id == "mlx-community/Qwen3.5-9B-Instruct-4bit"
    assert models[0].name == "Qwen 3.5 9B (4-bit MLX)"
    assert models[0].size_gb == 5.5
    assert models[0].context_window == 32768
    assert models[1].id == "mlx-community/Qwen3.5-27B-Instruct-4bit"
    assert models[1].size_gb == 16.0


@pytest.mark.asyncio
async def test_list_models_not_installed(mlx_lm_uninstalled):
    """Test list_models when mlx_lm is not available."""
    backend = MLXLMBackend()

    with pytest.raises(SummarizerModelMissing, match="mlx_lm not installed"):
        await backend.list_models()


@pytest.mark.asyncio
async def test_generate_stream_success(mock_mlx_lm):
    backend = MLXLMBackend()
    params = GenerateParams(temperature=0.8, max_tokens=256, top_p=0.95)

    tokens = []
    async for token in backend.generate_stream("test-model", "test prompt", params):
        tokens.append(token)

    assert tokens == ["Token", " one", " two"]


@pytest.mark.asyncio
async def test_generate_stream_not_installed(mlx_lm_uninstalled):
    """Test generate_stream when mlx_lm is not available."""
    backend = MLXLMBackend()

    params = GenerateParams()
    with pytest.raises(SummarizerModelMissing, match="mlx_lm not installed"):
        async for _ in backend.generate_stream("model", "prompt", params):
            pass


@pytest.mark.asyncio
async def test_generate_stream_import_error(mlx_lm_uninstalled):
    """Test generate_stream when mlx_lm import fails during generate."""
    backend = MLXLMBackend()
    # Mark as available so we pass the first check
    backend._mlx_available = True

    params = GenerateParams()
    with pytest.raises(SummarizerModelMissing, match="mlx_lm not installed"):
        async for _ in backend.generate_stream("model", "prompt", params):
            pass


@pytest.mark.asyncio
async def test_generate_stream_attribute_error(monkeypatch: pytest.MonkeyPatch):
    """Test generate_stream when mlx_lm API is incompatible."""

    def _generate(**kwargs: Any):
        raise AttributeError("generate not found")

    fake_mlx = SimpleNamespace(generate=_generate)
    monkeypatch.setitem(sys.modules, "mlx_lm", fake_mlx)

    backend = MLXLMBackend()
    params = GenerateParams()

    with pytest.raises(SummarizerError, match="mlx_lm API incompatibility"):
        async for _ in backend.generate_stream("model", "prompt", params):
            pass


@pytest.mark.asyncio
async def test_generate_stream_runtime_error(monkeypatch: pytest.MonkeyPatch):
    """Test generate_stream when mlx_lm raises runtime error."""

    def _generate(**kwargs: Any):
        raise RuntimeError("CUDA out of memory")

    fake_mlx = SimpleNamespace(generate=_generate)
    monkeypatch.setitem(sys.modules, "mlx_lm", fake_mlx)

    backend = MLXLMBackend()
    params = GenerateParams()

    with pytest.raises(SummarizerError, match="RuntimeError: CUDA out of memory"):
        async for _ in backend.generate_stream("model", "prompt", params):
            pass


@pytest.mark.asyncio
async def test_backend_name(mock_mlx_lm):
    backend = MLXLMBackend()
    assert backend.name == "mlx_lm"


@pytest.mark.asyncio
async def test_generate_aggregates_stream(mock_mlx_lm):
    """Test that generate() aggregates generate_stream()."""
    backend = MLXLMBackend()
    params = GenerateParams()

    result = await backend.generate("test-model", "test prompt", params)
    assert result == "Token one two"
