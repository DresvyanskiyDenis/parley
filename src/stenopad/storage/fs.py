from __future__ import annotations

from pathlib import Path

from stenopad.config.paths import ensure_layout


def meeting_audio_dir(meeting_id: str) -> Path:
    """Return the audio directory for a meeting."""
    layout = ensure_layout()
    audio_dir = layout["audio"] / meeting_id
    audio_dir.mkdir(parents=True, exist_ok=True)
    return audio_dir


def meeting_transcript_dir(meeting_id: str) -> Path:
    """Return the transcript directory for a meeting."""
    layout = ensure_layout()
    transcript_dir = layout["transcripts"] / meeting_id
    transcript_dir.mkdir(parents=True, exist_ok=True)
    return transcript_dir


def meeting_summaries_dir(meeting_id: str) -> Path:
    """Return the summaries directory for a meeting."""
    layout = ensure_layout()
    summaries_dir = layout["summaries"] / meeting_id
    summaries_dir.mkdir(parents=True, exist_ok=True)
    return summaries_dir


def meeting_prompts_dir(meeting_id: str) -> Path:
    """Return the prompts directory for a meeting."""
    layout = ensure_layout()
    prompts_dir = layout["prompts"] / meeting_id
    prompts_dir.mkdir(parents=True, exist_ok=True)
    return prompts_dir
