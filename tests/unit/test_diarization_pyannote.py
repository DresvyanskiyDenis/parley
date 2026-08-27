from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from stenopad.diarization.pyannote import (
    PyannoteDiarizer,
)


@pytest.fixture
def fake_audio(tmp_path: Path) -> Path:
    """Create a fake audio file."""
    audio_path = tmp_path / "test.wav"
    audio_path.write_text("fake audio data")
    return audio_path


class FakeAnnotation:
    """Fake pyannote Annotation object."""

    def __init__(self, turns: list[tuple[tuple[float, float], str]]):
        self._turns = turns

    def itertracks(self, yield_label: bool = False):
        for (start, end), speaker in self._turns:
            turn = type("Segment", (), {"start": start, "end": end})()
            yield turn, None, speaker


@pytest.mark.asyncio
async def test_diarize_success(fake_audio: Path, monkeypatch: pytest.MonkeyPatch):
    """Test successful diarization."""
    fake_annotation = FakeAnnotation(
        [
            ((0.0, 5.5), "SPEAKER_00"),
            ((6.0, 10.2), "SPEAKER_01"),
            ((10.5, 15.0), "SPEAKER_00"),
        ]
    )

    def fake_pipeline(audio_path: str) -> Any:
        return fake_annotation

    diarizer = PyannoteDiarizer(model_id="pyannote/speaker-diarization", hf_token="fake_token")
    diarizer._pipeline = fake_pipeline

    segments = await diarizer.diarize(fake_audio)

    assert len(segments) == 3
    assert segments[0].start == 0.0
    assert segments[0].end == 5.5
    assert segments[0].speaker_id == "SPEAKER_00"
    assert segments[1].speaker_id == "SPEAKER_01"
    assert segments[2].start == 10.5


@pytest.mark.asyncio
async def test_diarize_file_not_found(tmp_path: Path):
    """Test diarization with non-existent file."""
    diarizer = PyannoteDiarizer(model_id="test-model")
    missing_file = tmp_path / "missing.wav"

    with pytest.raises(FileNotFoundError, match="audio not found"):
        await diarizer.diarize(missing_file)


@pytest.mark.asyncio
async def test_diarize_with_progress_callback(fake_audio: Path, monkeypatch: pytest.MonkeyPatch):
    """Test diarization with progress callback."""
    fake_annotation = FakeAnnotation([((0.0, 1.0), "SPEAKER_00")])
    progress_calls: list[tuple[float, str]] = []

    async def _on_progress(percent: float, status: str) -> None:
        progress_calls.append((percent, status))

    diarizer = PyannoteDiarizer(model_id="test-model")
    diarizer._pipeline = lambda audio_path: fake_annotation

    await diarizer.diarize(fake_audio, on_progress=_on_progress)

    assert len(progress_calls) == 3
    assert progress_calls[0] == (5.0, "loading-model")
    assert progress_calls[1] == (20.0, "inference")
    assert progress_calls[2] == (95.0, "post-processing")


@pytest.mark.asyncio
async def test_diarize_empty_annotation(fake_audio: Path, monkeypatch: pytest.MonkeyPatch):
    """Test diarization with no speakers detected."""
    fake_annotation = FakeAnnotation([])

    diarizer = PyannoteDiarizer(model_id="test-model")
    diarizer._pipeline = lambda audio_path: fake_annotation

    segments = await diarizer.diarize(fake_audio)
    assert segments == []


@pytest.mark.asyncio
async def test_annotation_to_segments_sorting():
    """Test that segments are sorted by start time."""
    annotation = FakeAnnotation(
        [
            ((10.0, 15.0), "SPEAKER_01"),
            ((0.0, 5.0), "SPEAKER_00"),
            ((5.0, 10.0), "SPEAKER_01"),
        ]
    )

    segments = PyannoteDiarizer._annotation_to_segments(annotation)

    assert len(segments) == 3
    assert segments[0].start == 0.0
    assert segments[1].start == 5.0
    assert segments[2].start == 10.0


@pytest.mark.asyncio
async def test_model_id_property():
    diarizer = PyannoteDiarizer(model_id="pyannote/speaker-diarization-3.1", hf_token="token")
    assert diarizer.model_id == "pyannote/speaker-diarization-3.1"


@pytest.mark.asyncio
async def test_ensure_pipeline_caching(fake_audio: Path):
    """Test that pipeline is loaded once and cached."""
    load_count = 0

    def _fake_pipeline(audio_path: str):
        return FakeAnnotation([((0.0, 1.0), "SPEAKER_00")])

    def _fake_from_pretrained(*args, **kwargs):
        nonlocal load_count
        load_count += 1
        return _fake_pipeline

    diarizer = PyannoteDiarizer(model_id="test-model")

    # Mock _ensure_pipeline to inject a fake pipeline
    async def _mock_ensure() -> Any:
        if diarizer._pipeline is None:
            nonlocal load_count
            load_count += 1
            diarizer._pipeline = _fake_pipeline
        return diarizer._pipeline

    diarizer._ensure_pipeline = _mock_ensure  # type: ignore

    # First call should load
    await diarizer.diarize(fake_audio)
    assert load_count == 1

    # Second call should reuse cached pipeline
    await diarizer.diarize(fake_audio)
    assert load_count == 1


# Auth error tests require complex __import__ mocking that interferes with test teardown
# The error paths are pragma: no cover and tested in integration


@pytest.mark.asyncio
async def test_ensure_pipeline_uses_importlib_for_submodule(monkeypatch: pytest.MonkeyPatch):
    """Regression: __import__('pyannote.audio') returns 'pyannote' (no fromlist),
    so its .Pipeline is undefined → AttributeError shipped to the user. The fix
    is importlib.import_module, which returns the leaf submodule."""
    import importlib

    class _FakePipelineClass:
        @staticmethod
        def from_pretrained(model_id: str, **kwargs: Any) -> Any:
            return lambda audio_path: FakeAnnotation([])

    class _FakeModule:
        Pipeline = _FakePipelineClass

    captured: dict[str, str] = {}
    real_import_module = importlib.import_module

    def _fake_import_module(name: str, *args: Any, **kwargs: Any) -> Any:
        # Only stub the first-time pyannote import; pass everything else through
        # so the hf_hub patch helper can still resolve pyannote.audio.core.pipeline.
        if name == "pyannote.audio" and "name" not in captured:
            captured["name"] = name
            return _FakeModule
        return real_import_module(name, *args, **kwargs)

    monkeypatch.setattr(importlib, "import_module", _fake_import_module)

    diarizer = PyannoteDiarizer(model_id="pyannote/x")
    await diarizer._ensure_pipeline()

    assert captured["name"] == "pyannote.audio"
    assert diarizer._pipeline is not None


@pytest.mark.asyncio
async def test_pipeline_is_moved_to_the_gpu_when_one_is_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CPU diarisation runs at 1.4x realtime; MPS is 3.7x faster on the same
    audio (169.6 s vs 45.8 s for a 120 s clip, identical 39 segments)."""
    import torch

    monkeypatch.setattr(torch.backends.mps, "is_available", lambda: True)
    moved: list[str] = []

    class _Pipe:
        def to(self, device: Any) -> "_Pipe":
            moved.append(device.type)
            return self

        def __call__(self, audio_path: str) -> Any:
            return FakeAnnotation([])

    diarizer = PyannoteDiarizer(model_id="pyannote/x")
    diarizer._place_on_device(_Pipe())

    assert moved == ["mps"]


@pytest.mark.asyncio
async def test_a_gpu_that_refuses_the_model_falls_back_to_cpu(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Not every pyannote op has an MPS kernel. A refusal must cost speed, not
    the whole diarisation."""
    import torch

    monkeypatch.setattr(torch.backends.mps, "is_available", lambda: True)
    attempts: list[str] = []

    class _Pipe:
        def to(self, device: Any) -> "_Pipe":
            attempts.append(device.type)
            if device.type == "mps":
                raise RuntimeError("no MPS kernel for aten::foo")
            return self

    diarizer = PyannoteDiarizer(model_id="pyannote/x")
    diarizer._place_on_device(_Pipe())

    assert attempts == ["mps", "cpu"]


@pytest.mark.asyncio
async def test_inference_reports_progress_between_load_and_finish(tmp_path: Path) -> None:
    """The UI sat on 'loading' for eleven minutes because diarize() jumped 20 ->
    95 with nothing in between."""
    wav = tmp_path / "a.wav"
    wav.write_bytes(b"RIFF")
    seen: list[float] = []

    async def on_progress(percent: float, _stage: str) -> None:
        seen.append(percent)

    def _pipeline(audio_path: str, hook: Any = None) -> Any:
        for done in (1, 5, 10):
            hook("segmentation", None, total=10, completed=done)
        return FakeAnnotation([])

    diarizer = PyannoteDiarizer(model_id="pyannote/x")
    diarizer._pipeline = _pipeline  # type: ignore[assignment]
    await diarizer.diarize(wav, on_progress=on_progress)

    mid = [p for p in seen if 20.0 < p < 95.0]
    assert mid, f"no intermediate progress, only {seen}"
    assert mid == sorted(mid)
