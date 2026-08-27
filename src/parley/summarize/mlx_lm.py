from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from .backend import (
    GenerateParams,
    ModelInfo,
    SummarizerBackend,
    SummarizerError,
    SummarizerModelMissing,
)


class MLXLMBackend(SummarizerBackend):
    def __init__(self) -> None:
        self._mlx_available = False
        try:
            import mlx_lm  # noqa: F401

            self._mlx_available = True
        except ImportError:
            pass

    @property
    def name(self) -> str:
        return "mlx_lm"

    async def list_models(self) -> list[ModelInfo]:
        if not self._mlx_available:
            raise SummarizerModelMissing("mlx_lm not installed")

        return [
            ModelInfo(
                id="mlx-community/Qwen3.5-9B-Instruct-4bit",
                name="Qwen 3.5 9B (4-bit MLX)",
                size_gb=5.5,
                context_window=32768,
            ),
            ModelInfo(
                id="mlx-community/Qwen3.5-27B-Instruct-4bit",
                name="Qwen 3.5 27B (4-bit MLX)",
                size_gb=16.0,
                context_window=32768,
            ),
        ]

    async def generate_stream(
        self, model_id: str, prompt: str, params: GenerateParams
    ) -> AsyncIterator[str]:
        if not self._mlx_available:
            raise SummarizerModelMissing("mlx_lm not installed")

        try:
            import mlx_lm
        except ImportError as e:
            raise SummarizerModelMissing("mlx_lm not installed") from e

        queue: asyncio.Queue[str | None] = asyncio.Queue()

        def _generate_in_thread() -> None:
            try:
                # mlx_lm.generate's signature has shifted between releases —
                # older versions accepted (model, prompt, ...) by name; the
                # newer signature requires (model, tokenizer, prompt, ...).
                # Use Any to defer call-arg checking to runtime.
                generate_fn: Any = mlx_lm.generate
                for text_chunk in generate_fn(
                    model=model_id,
                    prompt=prompt,
                    max_tokens=params.max_tokens,
                    temp=params.temperature,
                    top_p=params.top_p,
                    verbose=False,
                ):
                    asyncio.run_coroutine_threadsafe(queue.put(text_chunk), loop).result()
                asyncio.run_coroutine_threadsafe(queue.put(None), loop).result()
            except AttributeError as e:
                error_msg = (
                    f"mlx_lm API incompatibility: {e}. "
                    "Please ensure mlx_lm supports streaming generation."
                )
                asyncio.run_coroutine_threadsafe(queue.put(f"__ERROR__:{error_msg}"), loop).result()
            except Exception as e:
                asyncio.run_coroutine_threadsafe(
                    queue.put(f"__ERROR__:{type(e).__name__}: {e}"), loop
                ).result()

        loop = asyncio.get_running_loop()
        thread_task = loop.run_in_executor(None, _generate_in_thread)

        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                if isinstance(item, str) and item.startswith("__ERROR__:"):
                    error_msg = item[len("__ERROR__:") :]
                    raise SummarizerError(error_msg)
                yield item
        finally:
            await thread_task
