"""Browser-capture fallback: receive MediaRecorder chunks, land a WAV.

The Swift process tap is the default capture path and the only one that can
record another app's audio on macOS. This module is what happens when it is
unavailable — no helper binary, or the user never granted Screen Recording.
The browser then records with `MediaRecorder` and streams the result here.

Two properties matter more than throughput:

* **Append-only on disk.** Every chunk is fsync-free but written straight
  through to a `.part` file. If the tab crashes forty minutes in, the audio up
  to that point is still on disk and can be finalised by hand.
* **The client never names a file.** It gets an opaque session id; the paths
  live here. That is what keeps the traversal guard on `/media` meaningful.

The final transcode is ffmpeg's job, because the rest of the pipeline reads
16 kHz stereo PCM WAV with the `wave` module and nothing else.
"""

from __future__ import annotations

import asyncio
import secrets
import shutil
import wave
from dataclasses import dataclass, field
from pathlib import Path

# What the transcription stack expects; the Swift helper writes exactly this.
TARGET_SAMPLE_RATE = 16_000
TARGET_CHANNELS = 2

# One MediaRecorder timeslice is a few hundred KB at most. Anything larger is
# either a bug or someone probing the endpoint.
MAX_CHUNK_BYTES = 8 * 1024 * 1024


class UploadError(RuntimeError):
    """The upload could not be started, extended or finalised."""


@dataclass
class UploadSession:
    """One in-flight browser recording."""

    session_id: str
    meeting_id: str
    part_path: Path
    output_path: Path
    bytes_received: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class UploadManager:
    """Owns the live upload sessions for one server process."""

    def __init__(self, audio_dir: Path) -> None:
        self._audio_dir = audio_dir
        self._sessions: dict[str, UploadSession] = {}

    def get(self, session_id: str) -> UploadSession:
        session = self._sessions.get(session_id)
        if session is None:
            raise UploadError(f"Unknown upload session: {session_id}")
        return session

    def start(self, meeting_id: str) -> UploadSession:
        self._audio_dir.mkdir(parents=True, exist_ok=True)
        session = UploadSession(
            session_id=secrets.token_urlsafe(16),
            meeting_id=meeting_id,
            part_path=self._audio_dir / f"{meeting_id}.webm.part",
            output_path=self._audio_dir / f"{meeting_id}.wav",
        )
        # Truncate any leftover from an abandoned attempt at the same meeting.
        session.part_path.write_bytes(b"")
        self._sessions[session.session_id] = session
        return session

    async def append(self, session_id: str, chunk: bytes) -> int:
        if len(chunk) > MAX_CHUNK_BYTES:
            raise UploadError(f"Chunk of {len(chunk)} bytes exceeds the {MAX_CHUNK_BYTES} limit")
        session = self.get(session_id)
        async with session.lock:
            # Chunks arrive as separate requests and may overlap in flight; the
            # lock is what keeps them in order in the file.
            await asyncio.to_thread(_append_bytes, session.part_path, chunk)
            session.bytes_received += len(chunk)
            return session.bytes_received

    async def finish(self, session_id: str) -> tuple[Path, float]:
        session = self.get(session_id)
        async with session.lock:
            if session.bytes_received == 0:
                self.discard(session_id)
                raise UploadError("No audio was received for this session")
            await transcode_to_wav(session.part_path, session.output_path)
            session.part_path.unlink(missing_ok=True)
        self._sessions.pop(session_id, None)
        return session.output_path, wav_duration_seconds(session.output_path)

    def discard(self, session_id: str) -> None:
        session = self._sessions.pop(session_id, None)
        if session is not None:
            session.part_path.unlink(missing_ok=True)


def _append_bytes(path: Path, chunk: bytes) -> None:
    with path.open("ab") as handle:
        handle.write(chunk)


async def transcode_to_wav(source: Path, destination: Path) -> None:
    """WebM/Opus in, 16 kHz stereo PCM WAV out.

    Fails loud when ffmpeg is missing: silently leaving a .webm behind would
    surface much later as an unreadable recording.
    """
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise UploadError(
            "ffmpeg is required to convert browser recordings. Install it "
            "(`brew install ffmpeg`), or use the native capture helper."
        )
    proc = await asyncio.create_subprocess_exec(
        ffmpeg,
        "-y",
        "-i",
        str(source),
        "-ac",
        str(TARGET_CHANNELS),
        "-ar",
        str(TARGET_SAMPLE_RATE),
        "-c:a",
        "pcm_s16le",
        str(destination),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()
    if proc.returncode != 0:
        raise UploadError(
            f"ffmpeg exited {proc.returncode}: {stderr.decode(errors='replace').strip()[-500:]}"
        )


def wav_duration_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as handle:
        frames = handle.getnframes()
        rate = handle.getframerate()
    return frames / rate if rate else 0.0
