from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass(frozen=True)
class Chunk:
    """A time-slice of audio for incremental transcription."""

    index: int
    start_sec: float
    end_sec: float
    path: Path | None  # None when dry-running (tests)


class ChunkPlan:
    """Plan for dividing audio into overlapping chunks."""

    def __init__(
        self,
        audio_path: Path,
        total_sec: float,
        chunk_duration_sec: float = 30.0,
        overlap_sec: float = 2.0,
    ) -> None:
        self.audio_path = audio_path
        self.total_sec = total_sec
        self.chunk_duration_sec = chunk_duration_sec
        self.overlap_sec = overlap_sec

    @classmethod
    def for_duration(cls, audio_path: Path, total_sec: float) -> "ChunkPlan":
        """Create a chunk plan for a known audio duration."""
        return cls(audio_path, total_sec)

    def chunks(self) -> list[Chunk]:
        """Generate the list of chunks with overlap."""
        chunks: list[Chunk] = []
        idx = 0
        start = 0.0

        while start < self.total_sec:
            end = min(start + self.chunk_duration_sec, self.total_sec)
            chunks.append(
                Chunk(
                    index=idx,
                    start_sec=start,
                    end_sec=end,
                    path=self.audio_path if self.audio_path.exists() else None,
                )
            )
            idx += 1
            start += self.chunk_duration_sec - self.overlap_sec

        return chunks


class StateFile:
    """Persistent state for resumable chunked transcription."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> set[int]:
        """Load the set of completed chunk indices."""
        if not self.path.exists():
            return set()

        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            return set(data.get("completed_chunks", []))
        except (json.JSONDecodeError, OSError):
            return set()

    def mark_done(self, idx: int) -> None:
        """Mark a chunk index as completed."""
        completed = self.load()
        completed.add(idx)

        data = {
            "completed_chunks": sorted(completed),
            "total_chunks": max(completed) + 1 if completed else 0,
            "last_updated": datetime.now(timezone.utc).isoformat(),
        }

        # Atomic write via temp file
        tmp_path = self.path.with_suffix(".tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp_path, self.path)

    def reset(self) -> None:
        """Clear the state file."""
        if self.path.exists():
            self.path.unlink()
