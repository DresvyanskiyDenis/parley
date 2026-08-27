"""The supervisor must not start a second server next to an existing one."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from stenopad.bundle import resource_root
from stenopad.llm import server as llm_server
from stenopad.llm.server import (
    LlamaServer,
    LlamaServerError,
    active_base_url,
    resolve_llama_binary,
    set_active_base_url,
)


def test_resolve_binary_honours_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = tmp_path / "llama-server"
    fake.write_text("")
    monkeypatch.setenv("STENOPAD_LLAMA_BIN", str(fake))
    assert resolve_llama_binary() == fake


def test_resolve_binary_rejects_a_missing_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STENOPAD_LLAMA_BIN", "/nope/llama-server")
    with pytest.raises(LlamaServerError, match="does not point at a file"):
        resolve_llama_binary()


def test_resolve_binary_prefers_the_bundled_copy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STENOPAD_LLAMA_BIN", raising=False)
    bundled = resource_root() / "native" / "llama.cpp" / "llama-server"
    if not bundled.is_file():
        pytest.skip("no llama-server shipped in native/")
    assert resolve_llama_binary() == bundled


def test_active_base_url_falls_back_to_the_configured_one() -> None:
    set_active_base_url(None)
    assert active_base_url("http://configured/v1") == "http://configured/v1"


def test_active_base_url_prefers_a_spawned_server() -> None:
    set_active_base_url("http://127.0.0.1:8899/v1")
    try:
        assert active_base_url("http://configured/v1") == "http://127.0.0.1:8899/v1"
    finally:
        set_active_base_url(None)


@pytest.mark.anyio
async def test_start_leaves_an_existing_server_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    async def answers(base_url: str, timeout: float) -> bool:
        return True

    monkeypatch.setattr(llm_server, "_answers", answers)

    def explode() -> Path:
        raise AssertionError("must not look for a binary when a server already answers")

    monkeypatch.setattr(llm_server, "resolve_llama_binary", explode)

    supervisor = LlamaServer(
        external_base_url="http://127.0.0.1:8888/v1",
        repo_id="unsloth/x",
        filename="x.gguf",
        port=8899,
    )
    status = await supervisor.start()
    assert status.source == "external"
    assert status.base_url == "http://127.0.0.1:8888/v1"


@pytest.mark.anyio
async def test_a_missing_gguf_degrades_instead_of_raising(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """No weights means no summariser, not a server that refuses to boot."""

    async def answers(base_url: str, timeout: float) -> bool:
        return False

    fake = tmp_path / "llama-server"
    fake.write_text("")
    monkeypatch.setattr(llm_server, "_answers", answers)
    monkeypatch.setenv("STENOPAD_LLAMA_BIN", str(fake))

    def missing(repo_id: str, filename: str) -> Path:
        raise LlamaServerError("not in the HuggingFace cache")

    monkeypatch.setattr(llm_server, "resolve_gguf", missing)

    supervisor = LlamaServer(
        external_base_url="http://127.0.0.1:8888/v1",
        repo_id="unsloth/x",
        filename="x.gguf",
        port=8899,
    )
    status = await supervisor.start()
    assert status.source == "unavailable"
    assert "HuggingFace cache" in status.detail
    assert os.environ["STENOPAD_LLAMA_BIN"] == str(fake)
