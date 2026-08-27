from __future__ import annotations

import json
from pathlib import Path

import pytest

from stenopad.audit.logger import AuditLogger
from stenopad.config.settings import Settings, get_settings
from stenopad.models.messages import OutgoingMessage, UpdateSettingsRequest
from stenopad.sidecar.handlers import handle_update_settings
from stenopad.sidecar.jobs import JobManager
from stenopad.storage.db import Database


def test_save_and_load_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    original = Settings()
    # Not the shipped default, whatever that currently is — the point is that a
    # fresh Settings does not see it until the overrides are loaded.
    shipped = original.default_small_model
    original.default_small_model = "qwen3.5:4b"
    original.save_to_disk(path)

    assert path.exists()

    fresh = Settings()
    assert fresh.default_small_model == shipped
    applied = fresh.load_overrides_from_disk(path)

    assert "default_small_model" in applied
    assert fresh.default_small_model == "qwen3.5:4b"


def test_load_skips_unknown_fields(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps({"default_small_model": "qwen3.5:4b", "removed_legacy_field": "x"}),
        encoding="utf-8",
    )

    fresh = Settings()
    applied = fresh.load_overrides_from_disk(path)

    assert fresh.default_small_model == "qwen3.5:4b"
    assert "default_small_model" in applied
    assert "removed_legacy_field" not in applied


def test_load_missing_file_returns_empty_list(tmp_path: Path) -> None:
    path = tmp_path / "does-not-exist.json"
    fresh = Settings()
    assert fresh.load_overrides_from_disk(path) == []


def test_load_malformed_json_returns_empty_list(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text("not json {{{", encoding="utf-8")

    fresh = Settings()
    assert fresh.load_overrides_from_disk(path) == []


def test_save_is_atomic(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    s = Settings()
    s.save_to_disk(path)

    entries = sorted(p.name for p in tmp_path.iterdir())
    assert entries == ["settings.json"]


def test_save_creates_parent_dirs(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "deeper" / "settings.json"
    s = Settings()
    s.save_to_disk(path)
    assert path.exists()


@pytest.mark.asyncio
async def test_handle_update_settings_persists_to_disk(
    tmp_db: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End-to-end: a successful update_settings IPC call must leave the persisted
    value on disk so the next sidecar boot sees it before JS pushes."""
    # Redirect the persisted path into tmp_path so we don't clobber the user's
    # real app-support file (and so the assertion is hermetic).
    target = tmp_path / "settings.json"
    monkeypatch.setattr(
        "stenopad.config.settings.persisted_settings_path",
        lambda: target,
    )

    settings = get_settings()
    original_live = settings.stt_engine_live

    audit = AuditLogger(tmp_db)
    jobs = JobManager()
    responses: list[OutgoingMessage] = []

    async def send(msg: OutgoingMessage) -> None:
        responses.append(msg)

    try:
        request = UpdateSettingsRequest(updates={"stt_engine_live": "whisper"})
        await handle_update_settings(tmp_db, audit, request, send, jobs)

        assert len(responses) == 1
        assert responses[0].type == "settings_updated"
        assert target.exists()

        on_disk = json.loads(target.read_text(encoding="utf-8"))
        assert on_disk["stt_engine_live"] == "whisper"
    finally:
        get_settings().apply_updates({"stt_engine_live": original_live})


def test_load_rejects_stale_diarization_model(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Stale/incompatible diarization model in persisted settings.json is rejected,
    so the in-memory default remains in effect."""
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "default_small_model": "qwen3.5:4b",
                "diarization_model": "pyannote/speaker-diarization-community-1",
            }
        ),
        encoding="utf-8",
    )

    fresh = Settings()
    with caplog.at_level("WARNING"):
        applied = fresh.load_overrides_from_disk(path)

    assert fresh.default_small_model == "qwen3.5:4b"
    assert "default_small_model" in applied

    assert fresh.diarization_model == "pyannote/speaker-diarization-3.1"
    assert "diarization_model" not in applied

    assert any(
        "pyannote/speaker-diarization-community-1" in record.message
        and "allowlist" in record.message
        for record in caplog.records
    )


def test_apply_updates_rejects_invalid_literal() -> None:
    """apply_updates must reject values that violate Literal constraints."""
    s = Settings()
    with pytest.raises(ValueError, match="invalid value.*stt_backend"):
        s.apply_updates({"stt_backend": "bogus_engine"})


def test_apply_updates_coerces_compatible_types() -> None:
    """apply_updates should coerce compatible types (str->int, str->bool)."""
    s = Settings()
    s.apply_updates({"retention_days": "30", "enable_diarization": "false"})
    assert s.retention_days == 30
    assert isinstance(s.retention_days, int)
    assert s.enable_diarization is False
    assert isinstance(s.enable_diarization, bool)


def test_apply_updates_enforces_diarization_allowlist() -> None:
    """apply_updates must reject diarization_model values outside the allowlist."""
    s = Settings()
    with pytest.raises(ValueError, match="allowlist"):
        s.apply_updates({"diarization_model": "pyannote/speaker-diarization-community-1"})


def test_load_self_heals_type_mismatches(tmp_path: Path) -> None:
    """load_overrides_from_disk coerces type mismatches and skips invalid Literals."""
    path = tmp_path / "settings.json"
    path.write_text(
        '{"retention_days":"42","enable_diarization":"true","stt_backend":"bogus"}',
        encoding="utf-8",
    )

    s = Settings()
    applied = s.load_overrides_from_disk(path)

    assert "retention_days" in applied
    assert s.retention_days == 42
    assert isinstance(s.retention_days, int)

    assert "enable_diarization" in applied
    assert s.enable_diarization is True
    assert isinstance(s.enable_diarization, bool)

    assert "stt_backend" not in applied
    assert s.stt_backend == "whisper"
