from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from pydantic import BaseModel


class ModelInfo(BaseModel):
    id: str
    name: str
    size_gb: float | None = None
    context_window: int | None = None


class GenerateParams(BaseModel):
    temperature: float = 0.7
    max_tokens: int = 2048
    top_p: float = 0.9
    stop: list[str] | None = None


class SummarizerError(RuntimeError):
    pass


class SummarizerModelMissing(SummarizerError):
    pass


class SummarizerBackend(ABC):
    @property
    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    async def list_models(self) -> list[ModelInfo]: ...

    @abstractmethod
    def generate_stream(
        self, model_id: str, prompt: str, params: GenerateParams
    ) -> AsyncIterator[str]: ...

    async def generate(self, model_id: str, prompt: str, params: GenerateParams) -> str:
        out = ""
        async for tok in self.generate_stream(model_id, prompt, params):
            out += tok
        return out
