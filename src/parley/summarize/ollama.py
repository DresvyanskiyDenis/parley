from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from .backend import (
    GenerateParams,
    ModelInfo,
    SummarizerBackend,
    SummarizerError,
    SummarizerModelMissing,
)


class OllamaBackend(SummarizerBackend):
    def __init__(self, host: str = "http://localhost:11434") -> None:
        self.host = host.rstrip("/")
        self._client: httpx.AsyncClient | None = None

    @property
    def name(self) -> str:
        return "ollama"

    def _get_client(self) -> httpx.AsyncClient:
        if not self._client:
            self._client = httpx.AsyncClient(timeout=httpx.Timeout(600.0))
        return self._client

    async def list_models(self) -> list[ModelInfo]:
        client = self._get_client()
        try:
            resp = await client.get(f"{self.host}/api/tags")
            resp.raise_for_status()
            data = resp.json()
            models = []
            for m in data.get("models", []):
                models.append(
                    ModelInfo(
                        id=m.get("name", ""),
                        name=m.get("name", ""),
                        size_gb=m.get("size", 0) / (1024**3) if "size" in m else None,
                    )
                )
            return models
        except httpx.HTTPError as e:
            raise SummarizerError(f"Failed to list Ollama models: {e}") from e

    async def generate_stream(
        self, model_id: str, prompt: str, params: GenerateParams
    ) -> AsyncIterator[str]:
        # Use /api/chat (not /api/generate). Instruction-tuned models like
        # qwen3.5 are trained against their chat template; /api/generate
        # passes the prompt raw and the model treats it as a completion,
        # which collapses structured-output prompts to one-line replies
        # (e.g. just "_None._" for a 3-section minute-taker template).
        # /api/chat wraps the message in the model's chat template, which
        # restores instruction-following.
        client = self._get_client()
        payload: dict[str, Any] = {
            "model": model_id,
            "messages": [{"role": "user", "content": prompt}],
            "stream": True,
            # qwen3.5 and other thinking models emit chain-of-thought into a
            # separate `message.thinking` field before producing
            # `message.content`. With our 2048-token cap that thinking phase
            # eats the entire budget on long prompts and content never
            # arrives → empty summary. Summaries are user-facing — we don't
            # need the reasoning trace, just the answer. `think: false`
            # disables thinking mode for models that support it; older
            # models silently ignore it.
            "think": False,
            "options": {
                "temperature": params.temperature,
                "num_predict": params.max_tokens,
                "top_p": params.top_p,
            },
        }
        if params.stop:
            payload["options"]["stop"] = params.stop

        try:
            content_chunks = 0
            thinking_chunks = 0
            async with client.stream("POST", f"{self.host}/api/chat", json=payload) as resp:
                if resp.status_code == 404:
                    raise SummarizerModelMissing(f"Model {model_id!r} not found in Ollama")
                resp.raise_for_status()

                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        chunk = json.loads(line)
                        if "error" in chunk:
                            error_msg = chunk["error"]
                            if "not found" in error_msg.lower():
                                raise SummarizerModelMissing(
                                    f"Model {model_id!r} not found: {error_msg}"
                                )
                            raise SummarizerError(f"Ollama error: {error_msg}")

                        # /api/chat streams {"message": {"role": "assistant",
                        # "content": "<token>"}, "done": false} per chunk.
                        msg = chunk.get("message") or {}
                        token = msg.get("content")
                        if token:
                            content_chunks += 1
                            yield token
                        # Track thinking-only chunks so we can diagnose servers
                        # that ignored "think: false" (requires Ollama 0.5.0+).
                        elif msg.get("thinking"):
                            thinking_chunks += 1

                        if chunk.get("done", False):
                            break
                    except json.JSONDecodeError:
                        continue
            if content_chunks == 0 and thinking_chunks > 0:
                raise SummarizerError(
                    f"Model {model_id!r} produced only chain-of-thought "
                    f"({thinking_chunks} thinking chunks, 0 content). The Ollama "
                    f"daemon likely ignored 'think: false' — upgrade to Ollama "
                    f"≥0.5.0 or pick a non-thinking model."
                )
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                raise SummarizerModelMissing(f"Model {model_id!r} not found in Ollama") from e
            raise SummarizerError(f"Ollama HTTP error: {e}") from e
        except httpx.HTTPError as e:
            raise SummarizerError(f"Ollama connection error: {e}") from e

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None
