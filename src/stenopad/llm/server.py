"""Own the LLM server instead of assuming one is already running.

The dev machine has llama-swap on `:8888` fronting a whole GGUF fleet. Nothing
else does. A shipped `.app` that talks to a hard-coded `127.0.0.1:8888` is a
summarise button that fails on every machine but one, so the app now checks
that address first and, if nothing answers, starts its own `llama-server` on a
private port against the GGUF in the HuggingFace cache.

Probe-then-spawn, not spawn-always: starting a second server on a machine that
already has one would hold a second copy of the weights in RAM for no reason.
Which path was taken is recorded on `status`, because "the summariser is
someone else's process" is exactly the kind of thing that must not be silent.
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

import httpx

from stenopad.bundle import resource_root

logger = logging.getLogger(__name__)

# A cold llama-server mmaps several GB before it answers /health.
_READY_TIMEOUT = 180.0
_READY_POLL = 0.5
# The pre-existing server either answers immediately or is not there at all.
_PROBE_TIMEOUT = 1.5


class LlamaServerError(RuntimeError):
    """The LLM server could not be located, started, or reached."""


@dataclass(frozen=True)
class LlamaStatus:
    """What the summariser will actually talk to, and why."""

    base_url: str
    source: str  # "external" | "spawned" | "unavailable"
    detail: str = ""


# Set once, by the supervisor, when it actually started a server. Handlers read
# it in preference to `settings.openai_base_url` so a spawned server's port
# never has to be written back into the user's saved settings.
_ACTIVE_BASE_URL: str | None = None


def set_active_base_url(base_url: str | None) -> None:
    global _ACTIVE_BASE_URL
    _ACTIVE_BASE_URL = base_url


def active_base_url(configured: str) -> str:
    """Where the summariser should send requests right now."""
    return _ACTIVE_BASE_URL or configured


def resolve_llama_binary() -> Path:
    """Locate `llama-server`.

    Same order as the capture helper: explicit override, the copy shipped in
    the bundle, then PATH.
    """
    override = os.environ.get("STENOPAD_LLAMA_BIN")
    if override:
        path = Path(override).expanduser()
        if not path.is_file():
            raise LlamaServerError(f"STENOPAD_LLAMA_BIN does not point at a file: {path}")
        return path

    # Beside its dylibs, which it finds through @loader_path.
    bundled = resource_root() / "native" / "llama.cpp" / "llama-server"
    if bundled.is_file():
        return bundled

    found = shutil.which("llama-server")
    if found:
        return Path(found)

    raise LlamaServerError(
        "llama-server not found. Ship it in native/, put it on PATH, or set " "STENOPAD_LLAMA_BIN."
    )


def resolve_gguf(repo_id: str, filename: str) -> Path:
    """Find the GGUF in the HuggingFace cache without touching the network.

    Downloading is the "Download models" button's job, not the boot path's —
    a server start must never block on several gigabytes.
    """
    from huggingface_hub import try_to_load_from_cache

    hit = try_to_load_from_cache(repo_id=repo_id, filename=filename)
    if isinstance(hit, str) and Path(hit).is_file():
        return Path(hit)
    raise LlamaServerError(
        f"{repo_id}/{filename} is not in the HuggingFace cache. " "Run the model download first."
    )


async def _answers(base_url: str, timeout: float) -> bool:
    """True if something OpenAI-compatible is listening at `base_url`."""
    url = base_url.rstrip("/") + "/models"
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(url)
    except Exception:
        return False
    return response.status_code < 500


class LlamaServer:
    """Starts `llama-server` on demand and stops it with the app."""

    def __init__(
        self,
        *,
        external_base_url: str,
        repo_id: str,
        filename: str,
        port: int,
        context_size: int = 32768,
    ) -> None:
        self._external = external_base_url
        self._repo_id = repo_id
        self._filename = filename
        self._port = port
        self._context_size = context_size
        self._process: asyncio.subprocess.Process | None = None
        self.status = LlamaStatus(base_url=external_base_url, source="unavailable")

    @property
    def own_base_url(self) -> str:
        return f"http://127.0.0.1:{self._port}/v1"

    async def start(self) -> LlamaStatus:
        """Use an existing server if there is one, else start ours."""
        if await _answers(self._external, _PROBE_TIMEOUT):
            self.status = LlamaStatus(
                base_url=self._external,
                source="external",
                detail="a server was already listening; left it alone",
            )
            logger.info("llm: using the server already on %s", self._external)
            return self.status

        try:
            binary = resolve_llama_binary()
            model = resolve_gguf(self._repo_id, self._filename)
        except LlamaServerError as exc:
            self.status = LlamaStatus(
                base_url=self._external, source="unavailable", detail=str(exc)
            )
            logger.warning("llm: not starting a server — %s", exc)
            return self.status

        self._process = await asyncio.create_subprocess_exec(
            str(binary),
            "-m",
            str(model),
            "--host",
            "127.0.0.1",
            "--port",
            str(self._port),
            "-c",
            str(self._context_size),
            "-ngl",
            "99",
            "--flash-attn",
            "on",
            "--jinja",
            # Never a thinking model under a token cap: it spends the whole
            # budget on chain-of-thought and returns an empty summary.
            "--reasoning",
            "off",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        logger.info("llm: started llama-server pid=%s on port %s", self._process.pid, self._port)

        if await self._wait_ready():
            self.status = LlamaStatus(
                base_url=self.own_base_url,
                source="spawned",
                detail=f"llama-server on port {self._port} serving {model.name}",
            )
        else:
            await self.shutdown()
            self.status = LlamaStatus(
                base_url=self._external,
                source="unavailable",
                detail=f"llama-server did not become ready within {_READY_TIMEOUT:.0f}s",
            )
            logger.warning("llm: %s", self.status.detail)
        return self.status

    async def _wait_ready(self) -> bool:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + _READY_TIMEOUT
        while loop.time() < deadline:
            if self._process is not None and self._process.returncode is not None:
                return False
            if await _answers(self.own_base_url, _PROBE_TIMEOUT):
                return True
            await asyncio.sleep(_READY_POLL)
        return False

    async def shutdown(self) -> None:
        """Ask politely, then kill. Called from the FastAPI lifespan exit."""
        process = self._process
        self._process = None
        if process is None or process.returncode is not None:
            return
        process.terminate()
        try:
            await asyncio.wait_for(process.wait(), timeout=10.0)
        except (TimeoutError, asyncio.TimeoutError):
            process.kill()
            await process.wait()
