"""Ollama model administration: list and pull models."""

from __future__ import annotations

import logging
from typing import Any, AsyncIterator

import httpx

logger = logging.getLogger(__name__)


async def list_models(host: str = "http://localhost:11434") -> list[dict[str, Any]]:
    """List currently installed Ollama models.

    Args:
        host: Ollama host URL

    Returns:
        List of model dicts from the /api/tags response

    Raises:
        httpx.HTTPError: if the request fails
    """
    async with httpx.AsyncClient() as client:
        response = await client.get(f"{host}/api/tags", timeout=10.0)
        response.raise_for_status()
        data = response.json()
        models: list[dict[str, Any]] = data.get("models", [])
        return models


async def pull_model(
    name: str, host: str = "http://localhost:11434"
) -> AsyncIterator[dict[str, Any]]:
    """Pull an Ollama model with streaming progress.

    Yields NDJSON progress dicts until status == "success".

    Args:
        name: Model name (e.g. "llama3.1:8b")
        host: Ollama host URL

    Yields:
        Progress dicts with keys like: status, digest, total, completed

    Raises:
        httpx.HTTPError: if the request fails
    """
    async with httpx.AsyncClient(timeout=None) as client:
        async with client.stream(
            "POST",
            f"{host}/api/pull",
            json={"name": name, "stream": True},
        ) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                import json

                progress = json.loads(line)
                yield progress
                if progress.get("status") == "success":
                    break
