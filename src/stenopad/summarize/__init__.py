from __future__ import annotations

from typing import Any

from .backend import (
    GenerateParams,
    ModelInfo,
    SummarizerBackend,
    SummarizerError,
    SummarizerModelMissing,
)
from .mlx_lm import MLXLMBackend
from .mock import MockBackend
from .ollama import OllamaBackend
from .openai_compat import OpenAICompatBackend


def get_backend(name: str, **kwargs: Any) -> SummarizerBackend:
    if name == "ollama":
        return OllamaBackend(**kwargs)
    if name == "mlx_lm":
        return MLXLMBackend(**kwargs)
    if name == "openai_compat":
        return OpenAICompatBackend(**kwargs)
    if name == "mock":
        return MockBackend(**kwargs)
    raise ValueError(f"unknown summarizer backend: {name!r}")


__all__ = [
    "SummarizerBackend",
    "ModelInfo",
    "GenerateParams",
    "SummarizerError",
    "SummarizerModelMissing",
    "OllamaBackend",
    "MLXLMBackend",
    "OpenAICompatBackend",
    "MockBackend",
    "get_backend",
]
