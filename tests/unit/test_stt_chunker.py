from __future__ import annotations

from pathlib import Path


from stenopad.stt.chunker import ChunkPlan, StateFile


class TestChunkPlan:
    """Tests for ChunkPlan."""

    def test_chunks_for_125_seconds(self, tmp_path: Path) -> None:
        """125 seconds of audio with 30s chunks and 2s overlap."""
        audio_path = tmp_path / "test.wav"
        audio_path.touch()  # Create dummy file

        plan = ChunkPlan.for_duration(audio_path, total_sec=125.0)
        chunks = plan.chunks()

        # Expected: 5 chunks at indices 0..4
        # Chunk 0: 0-30
        # Chunk 1: 28-58
        # Chunk 2: 56-86
        # Chunk 3: 84-114
        # Chunk 4: 112-125
        assert len(chunks) == 5

        assert chunks[0].index == 0
        assert chunks[0].start_sec == 0.0
        assert chunks[0].end_sec == 30.0

        assert chunks[1].index == 1
        assert chunks[1].start_sec == 28.0
        assert chunks[1].end_sec == 58.0

        assert chunks[2].index == 2
        assert chunks[2].start_sec == 56.0
        assert chunks[2].end_sec == 86.0

        assert chunks[3].index == 3
        assert chunks[3].start_sec == 84.0
        assert chunks[3].end_sec == 114.0

        assert chunks[4].index == 4
        assert chunks[4].start_sec == 112.0
        assert chunks[4].end_sec == 125.0

    def test_chunks_path_is_none_when_audio_missing(self, tmp_path: Path) -> None:
        """If audio file doesn't exist, chunk.path should be None."""
        audio_path = tmp_path / "nonexistent.wav"

        plan = ChunkPlan.for_duration(audio_path, total_sec=60.0)
        chunks = plan.chunks()

        for chunk in chunks:
            assert chunk.path is None

    def test_chunks_path_is_set_when_audio_exists(self, tmp_path: Path) -> None:
        """If audio file exists, chunk.path should be set."""
        audio_path = tmp_path / "exists.wav"
        audio_path.touch()

        plan = ChunkPlan.for_duration(audio_path, total_sec=60.0)
        chunks = plan.chunks()

        for chunk in chunks:
            assert chunk.path == audio_path


class TestStateFile:
    """Tests for StateFile."""

    def test_load_nonexistent_returns_empty_set(self, tmp_path: Path) -> None:
        """Loading from nonexistent file should return empty set."""
        state = StateFile(tmp_path / "state.json")
        assert state.load() == set()

    def test_mark_done_and_load_roundtrip(self, tmp_path: Path) -> None:
        """Marking chunks as done should persist and be loadable."""
        state_path = tmp_path / "state.json"
        state = StateFile(state_path)

        state.mark_done(0)
        state.mark_done(2)

        loaded = state.load()
        assert loaded == {0, 2}

    def test_mark_done_is_idempotent(self, tmp_path: Path) -> None:
        """Marking the same chunk multiple times should not duplicate."""
        state = StateFile(tmp_path / "state.json")

        state.mark_done(1)
        state.mark_done(1)
        state.mark_done(1)

        loaded = state.load()
        assert loaded == {1}

    def test_reset_clears_file(self, tmp_path: Path) -> None:
        """Reset should clear the state file."""
        state_path = tmp_path / "state.json"
        state = StateFile(state_path)

        state.mark_done(0)
        state.mark_done(1)
        assert state.load() == {0, 1}

        state.reset()
        assert state.load() == set()
        assert not state_path.exists()

    def test_load_corrupted_file_returns_empty_set(self, tmp_path: Path) -> None:
        """Loading from a corrupted file should return empty set."""
        state_path = tmp_path / "state.json"
        state_path.write_text("not valid json{{{")

        state = StateFile(state_path)
        assert state.load() == set()
