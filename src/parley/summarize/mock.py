from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from .backend import GenerateParams, ModelInfo, SummarizerBackend


class MockBackend(SummarizerBackend):
    @property
    def name(self) -> str:
        return "mock"

    async def list_models(self) -> list[ModelInfo]:
        return [
            ModelInfo(
                id="mock-small",
                name="Mock Small Model",
                size_gb=1.0,
                context_window=4096,
            ),
            ModelInfo(
                id="mock-large",
                name="Mock Large Model",
                size_gb=10.0,
                context_window=8192,
            ),
        ]

    async def generate_stream(
        self, model_id: str, prompt: str, params: GenerateParams
    ) -> AsyncIterator[str]:
        tokens = ["Mock ", "summary ", "of ", "meeting", "."]
        for token in tokens:
            await asyncio.sleep(0.01)
            yield token
