"""OpenAI-compatible chat backend — llama.cpp, llama-swap, Unsloth Studio, vLLM.

Any server exposing `/v1/chat/completions` works. On this Mac that is
llama-swap on `127.0.0.1:8888`, which fronts the whole GGUF fleet and loads a
model on demand, so the first request after a swap pays the load cost.
"""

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

# A cold 35B swap can take a couple of minutes before the first token.
_TIMEOUT = httpx.Timeout(900.0, connect=10.0)


class OpenAICompatBackend(SummarizerBackend):
    def __init__(
        self,
        host: str = "http://127.0.0.1:8888/v1",
        api_key: str = "not-needed",
    ) -> None:
        self.host = host.rstrip("/")
        self.api_key = api_key
        self._client: httpx.AsyncClient | None = None

    @property
    def name(self) -> str:
        return "openai_compat"

    def _get_client(self) -> httpx.AsyncClient:
        if not self._client:
            self._client = httpx.AsyncClient(
                timeout=_TIMEOUT,
                headers={"authorization": f"Bearer {self.api_key}"},
            )
        return self._client

    async def list_models(self) -> list[ModelInfo]:
        client = self._get_client()
        try:
            resp = await client.get(f"{self.host}/models")
            resp.raise_for_status()
            return [
                ModelInfo(id=m["id"], name=m.get("name") or m["id"])
                for m in resp.json().get("data", [])
                if m.get("id")
            ]
        except httpx.HTTPError as e:
            raise SummarizerError(f"Failed to list models at {self.host}: {e}") from e

    async def generate_stream(
        self, model_id: str, prompt: str, params: GenerateParams
    ) -> AsyncIterator[str]:
        client = self._get_client()
        payload: dict[str, Any] = {
            "model": model_id,
            "messages": [{"role": "user", "content": prompt}],
            "stream": True,
            "temperature": params.temperature,
            "max_tokens": params.max_tokens,
            "top_p": params.top_p,
        }
        if params.stop:
            payload["stop"] = params.stop

        content_chunks = 0
        reasoning_chunks = 0
        try:
            async with client.stream("POST", f"{self.host}/chat/completions", json=payload) as resp:
                if resp.status_code in (400, 404):
                    body = (await resp.aread()).decode("utf-8", "replace")
                    raise SummarizerModelMissing(f"Model {model_id!r} rejected: {body[:300]}")
                resp.raise_for_status()

                async for line in resp.aiter_lines():
                    line = line.strip()
                    # Server-sent events: payload lines are "data: {...}", and
                    # the stream ends with a literal "data: [DONE]".
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(chunk.get("error"), dict):
                        raise SummarizerError(f"Server error: {chunk['error'].get('message')}")
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    token = delta.get("content")
                    if token:
                        content_chunks += 1
                        yield token
                    # Thinking models stream chain-of-thought separately. We
                    # want the answer, not the trace — same reason the Ollama
                    # backend sends "think": false.
                    elif delta.get("reasoning_content"):
                        reasoning_chunks += 1
        except httpx.HTTPStatusError as e:
            raise SummarizerError(f"{self.host} returned {e.response.status_code}") from e
        except httpx.HTTPError as e:
            raise SummarizerError(f"Cannot reach {self.host}: {e}") from e

        if content_chunks == 0 and reasoning_chunks > 0:
            raise SummarizerError(
                f"Model {model_id!r} produced only chain-of-thought "
                f"({reasoning_chunks} chunks, 0 content). Start llama.cpp with "
                f"'--reasoning off' or pick a non-thinking model."
            )
