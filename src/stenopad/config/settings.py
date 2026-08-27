from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

_ALLOWED_DIARIZATION_MODELS = {
    "pyannote/speaker-diarization-3.1",
}


class Settings(BaseSettings):
    """Application settings loaded from environment and config files."""

    model_config = SettingsConfigDict(
        env_prefix="STENOPAD_",
        env_file=str(Path.home() / ".config" / "stenopad" / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        validate_assignment=True,
    )

    # Defaults target llama-swap on :8888 — see docs/adr/0005. The model ids
    # below are its ids, not Ollama tags, so switching `llm_backend` back to
    # `ollama` also means setting the two model names to Ollama tags.
    llm_backend: Literal["ollama", "mlx_lm", "openai_compat"] = "openai_compat"
    ollama_host: str = "http://localhost:11434"
    # Any OpenAI-compatible server: llama.cpp, llama-swap, Unsloth Studio, vLLM.
    openai_base_url: str = "http://127.0.0.1:8888/v1"
    openai_api_key: str = "not-needed"
    # One model for both tiers, deliberately. The fleet swaps exclusively, so a
    # small/large split would force a reload between two steps of the same
    # meeting. Qwen3.5-4B runs non-thinking (--reasoning off in llama-swap) at
    # 3.7 GB resident, against 22 GB for Ornith-35B; Ornith writes better prose
    # and is the one to switch to when a meeting is worth the memory. Never a
    # thinking model — under a token cap it spends the whole budget on
    # chain-of-thought and returns an empty summary.
    default_small_model: str = "unsloth/Qwen3.5-4B-MTP-GGUF"
    default_large_model: str = "unsloth/Qwen3.5-4B-MTP-GGUF"
    # The GGUF the bundled app serves itself when nothing answers on
    # `openai_base_url`. Same weights as the model ids above, named the way the
    # HuggingFace cache names them: a repo and a file inside it.
    llm_gguf_repo: str = "unsloth/Qwen3.5-4B-MTP-GGUF"
    llm_gguf_file: str = "Qwen3.5-4B-UD-Q4_K_XL.gguf"
    # Not 8888: that is llama-swap's, and the point of a private port is to
    # coexist with it rather than fight it for the socket.
    llm_port: int = 8899
    llm_autostart: bool = True
    stt_model: str = "mlx-community/whisper-large-v3-turbo"
    stt_backend: Literal["whisper", "parakeet"] = "whisper"
    stt_engine_live: Literal["whisper", "parakeet"] = "parakeet"
    stt_engine_final: Literal["whisper", "parakeet"] = "whisper"
    parakeet_model: str = "mlx-community/parakeet-tdt-0.6b-v2"
    diarization_model: str = "pyannote/speaker-diarization-3.1"
    ner_gliner_model: str = "knowledgator/gliner-pii-base-v1.0"
    huggingface_token: str | None = None
    retention_days: int | None = None
    vocab_boost: list[str] = []
    export_dir: Path | None = None
    show_live_transcript: bool = True
    enable_diarization: bool = True

    @field_validator("diarization_model")
    @classmethod
    def _validate_diarization_model(cls, v: str) -> str:
        if v not in _ALLOWED_DIARIZATION_MODELS:
            raise ValueError(
                f"diarization_model {v!r} not in allowlist {sorted(_ALLOWED_DIARIZATION_MODELS)}"
            )
        return v

    def apply_updates(self, updates: dict[str, Any]) -> list[str]:
        """Mutate in place. Returns list of applied field names. Raises ValueError on unknown field or invalid value."""
        valid = set(type(self).model_fields.keys())
        unknown = set(updates.keys()) - valid
        if unknown:
            raise ValueError(f"unknown settings fields: {sorted(unknown)}")
        for k, v in updates.items():
            try:
                setattr(self, k, v)
            except ValidationError as e:
                raise ValueError(f"invalid value for {k!r}: {e.errors()[0]['msg']}") from e
        return list(updates.keys())

    def save_to_disk(self, path: Path) -> None:
        """Write current settings to JSON. Best-effort; logs on failure."""
        # Atomic write via temp+rename so a crash mid-write can't leave a
        # half-formed JSON behind for the next boot to choke on.
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(path.suffix + ".tmp")
            payload = json.dumps(self.model_dump(mode="json"), indent=2, sort_keys=True)
            tmp.write_text(payload, encoding="utf-8")
            os.replace(tmp, path)
        except Exception:
            logger.exception("settings.save_to_disk failed for %s", path)

    def load_overrides_from_disk(self, path: Path) -> list[str]:
        """Apply persisted overrides from disk into this instance. Returns applied field names.

        Unknown / removed fields in the file are SKIPPED with a warning — a stale
        file from a previous build must not block boot. Invalid values are also skipped
        with a warning, ensuring self-healing from corrupted settings.json.
        """
        if not path.exists():
            return []
        try:
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except Exception:
            logger.exception("settings.load_overrides_from_disk: malformed file at %s", path)
            return []
        if not isinstance(data, dict):
            logger.warning("settings.load_overrides_from_disk: %s is not a JSON object", path)
            return []
        valid = set(type(self).model_fields.keys())
        applied: list[str] = []
        for key, value in data.items():
            if key not in valid:
                logger.warning("settings.load_overrides_from_disk: unknown field %r, skipping", key)
                continue
            try:
                setattr(self, key, value)
                applied.append(key)
            except ValidationError as e:
                logger.warning(
                    "settings.load_overrides_from_disk: invalid value for %r: %s, skipping",
                    key,
                    e.errors()[0]["msg"],
                )
                continue
        return applied


def persisted_settings_path() -> Path:
    """The on-disk location of the sidecar settings cache."""
    from stenopad.config.paths import app_support_dir

    return app_support_dir() / "settings.json"


def get_settings() -> Settings:
    """Always returns the live singleton — handlers must call this at request-time, never cache the return."""
    from stenopad.sidecar.handlers import _SETTINGS

    return _SETTINGS
