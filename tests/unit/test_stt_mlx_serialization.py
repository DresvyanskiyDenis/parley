"""MLX inference must never run two calls at once.

Two concurrent `parakeet.transcribe` calls SIGSEGV the interpreter; the
survivable form of the same race is `RuntimeError: There is no Stream(cpu, N)
in current thread`, which is what the live transcript loop hit on every window.
"""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import pytest

from stenopad.stt.mlx_runner import run_mlx
from stenopad.stt.parakeet import ParakeetTranscriber
from stenopad.stt.whisper import WhisperTranscriber


@pytest.mark.asyncio
async def test_run_mlx_never_overlaps_two_calls() -> None:
    live = 0
    peak = 0
    guard = threading.Lock()

    def work() -> None:
        nonlocal live, peak
        with guard:
            live += 1
            peak = max(peak, live)
        # Long enough that a second worker thread would be inside this window.
        threading.Event().wait(0.02)
        with guard:
            live -= 1

    await asyncio.gather(*(run_mlx(work) for _ in range(6)))

    assert peak == 1, f"{peak} MLX calls ran concurrently"


@pytest.mark.asyncio
async def test_run_mlx_uses_one_dedicated_thread() -> None:
    names = await asyncio.gather(*(run_mlx(threading.current_thread) for _ in range(4)))

    assert len({n.name for n in names}) == 1
    assert names[0].name.startswith("mlx")


@pytest.mark.asyncio
async def test_parakeet_transcribes_on_the_mlx_thread(tmp_path: Path) -> None:
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"RIFF")
    seen: list[str] = []

    def transcribe(_path: str, **_kw: object) -> MagicMock:
        seen.append(threading.current_thread().name)
        result = MagicMock()
        result.tokens = []
        result.text = ""
        return result

    model = MagicMock()
    model.transcribe = Mock(side_effect=transcribe)
    module = MagicMock()
    module.from_pretrained = Mock(return_value=model)

    transcriber = ParakeetTranscriber()
    with patch.dict("sys.modules", {"parakeet_mlx": module}):
        await transcriber.transcribe_file(wav)

    assert seen and seen[0].startswith("mlx")


@pytest.mark.asyncio
async def test_whisper_transcribes_on_the_mlx_thread(tmp_path: Path) -> None:
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"RIFF")
    seen: list[str] = []

    def transcribe(_path: str, **_kw: object) -> dict[str, object]:
        seen.append(threading.current_thread().name)
        return {"text": "", "segments": [], "language": "en"}

    runtime = MagicMock()
    runtime.transcribe = Mock(side_effect=transcribe)

    transcriber = WhisperTranscriber("mlx-community/whisper-large-v3-turbo")
    with patch.object(transcriber, "_ensure_runtime", return_value=runtime):
        await transcriber.transcribe(wav)

    assert seen and seen[0].startswith("mlx")
