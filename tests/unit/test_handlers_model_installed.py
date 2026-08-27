"""Unit tests for handle_model_installed."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from stenopad.models.messages import ModelInstalledRequest, ModelInstalledResult
from stenopad.sidecar.handlers import handle_model_installed


@pytest.fixture
def fake_hf_cache(tmp_path: Path) -> Path:
    """Create a fake HF cache directory with a model."""
    cache_dir = tmp_path / "huggingface" / "hub"
    model_dir = cache_dir / "models--mlx-community--whisper-large-v3-turbo"
    blob_dir = model_dir / "blobs"
    blob_dir.mkdir(parents=True, exist_ok=True)
    # Create a fake blob file
    (blob_dir / "abc123").write_bytes(b"fake model data" * 1000)
    return cache_dir


@pytest.mark.asyncio
async def test_hf_model_installed(fake_hf_cache: Path):
    """Test that an installed HF model is detected correctly."""
    responses = []

    async def mock_send(msg):
        responses.append(msg)

    request = ModelInstalledRequest(
        kind="stt_whisper",
        model_id="mlx-community/whisper-large-v3-turbo",
    )

    import os

    old_hf_cache = os.environ.get("HF_HUB_CACHE")
    os.environ["HF_HUB_CACHE"] = str(fake_hf_cache)
    try:
        await handle_model_installed(
            db=AsyncMock(), audit=AsyncMock(), request=request, send=mock_send, jobs=AsyncMock()
        )
    finally:
        if old_hf_cache is None:
            os.environ.pop("HF_HUB_CACHE", None)
        else:
            os.environ["HF_HUB_CACHE"] = old_hf_cache

    assert len(responses) == 1
    result = responses[0]
    assert isinstance(result, ModelInstalledResult)
    assert result.kind == "stt_whisper"
    assert result.model_id == "mlx-community/whisper-large-v3-turbo"
    assert result.installed is True
    assert result.size_bytes is not None
    assert result.size_bytes > 0
    assert result.path is not None


@pytest.mark.asyncio
async def test_hf_model_not_installed(tmp_path: Path):
    """Test that a missing HF model is detected correctly."""
    responses = []

    async def mock_send(msg):
        responses.append(msg)

    request = ModelInstalledRequest(
        kind="stt_whisper",
        model_id="mlx-community/nonexistent-model",
    )

    empty_cache = tmp_path / "empty_cache"
    empty_cache.mkdir()

    import os

    old_hf_cache = os.environ.get("HF_HUB_CACHE")
    os.environ["HF_HUB_CACHE"] = str(empty_cache)
    try:
        await handle_model_installed(
            db=AsyncMock(), audit=AsyncMock(), request=request, send=mock_send, jobs=AsyncMock()
        )
    finally:
        if old_hf_cache is None:
            os.environ.pop("HF_HUB_CACHE", None)
        else:
            os.environ["HF_HUB_CACHE"] = old_hf_cache

    assert len(responses) == 1
    result = responses[0]
    assert isinstance(result, ModelInstalledResult)
    assert result.kind == "stt_whisper"
    assert result.model_id == "mlx-community/nonexistent-model"
    assert result.installed is False
    assert result.size_bytes is None
    assert result.path is None


@pytest.mark.asyncio
async def test_mlx_lm_model_installed(fake_hf_cache: Path):
    """mlx_lm summaries resolve through the same HF cache as STT/NER models."""
    responses = []

    async def mock_send(msg):
        responses.append(msg)

    request = ModelInstalledRequest(
        kind="llm_mlx_lm",
        model_id="mlx-community/whisper-large-v3-turbo",  # present in fake_hf_cache
    )

    import os

    old_hf_cache = os.environ.get("HF_HUB_CACHE")
    os.environ["HF_HUB_CACHE"] = str(fake_hf_cache)
    try:
        await handle_model_installed(
            db=AsyncMock(), audit=AsyncMock(), request=request, send=mock_send, jobs=AsyncMock()
        )
    finally:
        if old_hf_cache is None:
            os.environ.pop("HF_HUB_CACHE", None)
        else:
            os.environ["HF_HUB_CACHE"] = old_hf_cache

    assert len(responses) == 1
    result = responses[0]
    assert isinstance(result, ModelInstalledResult)
    assert result.kind == "llm_mlx_lm"
    assert result.model_id == "mlx-community/whisper-large-v3-turbo"
    assert result.installed is True
    assert result.size_bytes is not None and result.size_bytes > 0
    assert result.path is not None


@pytest.mark.asyncio
async def test_mlx_lm_model_id_resolved_from_default_small_model(tmp_path: Path):
    """When model_id is omitted, llm_mlx_lm falls back to default_small_model."""
    responses = []

    async def mock_send(msg):
        responses.append(msg)

    request = ModelInstalledRequest(kind="llm_mlx_lm", model_id=None)

    empty_cache = tmp_path / "empty_cache"
    empty_cache.mkdir()

    import os

    old_hf_cache = os.environ.get("HF_HUB_CACHE")
    os.environ["HF_HUB_CACHE"] = str(empty_cache)
    try:
        # The handler re-imports get_settings locally, so patch the source
        # module (stenopad.config.settings), not the handlers namespace.
        with patch("stenopad.config.settings.get_settings") as mock_settings:
            mock_settings.return_value.default_small_model = (
                "mlx-community/Qwen3.5-9B-Instruct-4bit"
            )
            await handle_model_installed(
                db=AsyncMock(), audit=AsyncMock(), request=request, send=mock_send, jobs=AsyncMock()
            )
    finally:
        if old_hf_cache is None:
            os.environ.pop("HF_HUB_CACHE", None)
        else:
            os.environ["HF_HUB_CACHE"] = old_hf_cache

    assert len(responses) == 1
    result = responses[0]
    assert isinstance(result, ModelInstalledResult)
    assert result.kind == "llm_mlx_lm"
    assert result.model_id == "mlx-community/Qwen3.5-9B-Instruct-4bit"
    assert result.installed is False
    assert result.path is None


@pytest.mark.asyncio
async def test_ollama_model_installed():
    """Test that an installed Ollama model is detected correctly."""
    responses = []

    async def mock_send(msg):
        responses.append(msg)

    request = ModelInstalledRequest(
        kind="ollama",
        model_id="qwen3.5:9b",
    )

    async def mock_list_models(host: str):
        return [
            {"name": "qwen3.5:9b", "size": 5_000_000_000},
            {"name": "llama3:8b", "size": 4_000_000_000},
        ]

    with patch("stenopad.summarize.ollama_admin.list_models", mock_list_models):
        await handle_model_installed(
            db=AsyncMock(), audit=AsyncMock(), request=request, send=mock_send, jobs=AsyncMock()
        )

    assert len(responses) == 1
    result = responses[0]
    assert isinstance(result, ModelInstalledResult)
    assert result.kind == "ollama"
    assert result.model_id == "qwen3.5:9b"
    assert result.installed is True
    assert result.size_bytes == 5_000_000_000
    assert result.path is None  # Ollama hides paths


@pytest.mark.asyncio
async def test_ollama_model_not_installed():
    """Test that a missing Ollama model is detected correctly."""
    responses = []

    async def mock_send(msg):
        responses.append(msg)

    request = ModelInstalledRequest(
        kind="ollama",
        model_id="nonexistent:1b",
    )

    async def mock_list_models(host: str):
        return [
            {"name": "qwen3.5:9b", "size": 5_000_000_000},
        ]

    with patch("stenopad.summarize.ollama_admin.list_models", mock_list_models):
        await handle_model_installed(
            db=AsyncMock(), audit=AsyncMock(), request=request, send=mock_send, jobs=AsyncMock()
        )

    assert len(responses) == 1
    result = responses[0]
    assert isinstance(result, ModelInstalledResult)
    assert result.kind == "ollama"
    assert result.model_id == "nonexistent:1b"
    assert result.installed is False
    assert result.size_bytes is None
    assert result.path is None


@pytest.mark.asyncio
async def test_ollama_missing_model_id():
    """Test that ollama without explicit model_id raises error."""
    responses = []

    async def mock_send(msg):
        responses.append(msg)

    request = ModelInstalledRequest(
        kind="ollama",
        model_id=None,  # Missing required field for ollama
    )

    await handle_model_installed(
        db=AsyncMock(), audit=AsyncMock(), request=request, send=mock_send, jobs=AsyncMock()
    )

    assert len(responses) == 1
    # Should be an error event
    assert responses[0].type == "error"
    assert responses[0].error_code == "BAD_FIELD"


@pytest.mark.asyncio
async def test_model_id_resolved_from_settings(fake_hf_cache: Path):
    """Test that model_id is resolved from settings when not provided."""
    responses = []

    async def mock_send(msg):
        responses.append(msg)

    request = ModelInstalledRequest(
        kind="stt_whisper",
        model_id=None,  # Should resolve from settings
    )

    from types import SimpleNamespace
    import sys

    mock_constants = SimpleNamespace(HF_HUB_CACHE=str(fake_hf_cache))
    mock_hf_hub = SimpleNamespace(constants=mock_constants)
    sys.modules["huggingface_hub"] = mock_hf_hub  # type: ignore[assignment]
    sys.modules["huggingface_hub.constants"] = mock_constants  # type: ignore[assignment]

    with patch("stenopad.sidecar.handlers.get_settings") as mock_settings:
        mock_settings.return_value.stt_model = "mlx-community/whisper-large-v3-turbo"
        try:
            await handle_model_installed(
                db=AsyncMock(), audit=AsyncMock(), request=request, send=mock_send, jobs=AsyncMock()
            )
        finally:
            sys.modules.pop("huggingface_hub.constants", None)
            sys.modules.pop("huggingface_hub", None)

    assert len(responses) == 1
    result = responses[0]
    assert isinstance(result, ModelInstalledResult)
    assert result.model_id == "mlx-community/whisper-large-v3-turbo"
    assert result.installed is True
