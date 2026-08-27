from __future__ import annotations


import pytest

from stenopad.audit.logger import AuditLogger
from stenopad.config.settings import get_settings
from stenopad.models.messages import OutgoingMessage, UpdateSettingsRequest
from stenopad.sidecar.handlers import handle_update_settings
from stenopad.sidecar.jobs import JobManager
from stenopad.storage.db import Database


@pytest.mark.asyncio
async def test_apply_updates_success(tmp_db: Database) -> None:
    """Test that apply_updates mutates the singleton and returns applied fields."""
    settings = get_settings()
    original_llm = settings.llm_backend

    # Apply a valid update
    applied = settings.apply_updates({"llm_backend": "mlx_lm"})
    assert applied == ["llm_backend"]
    assert settings.llm_backend == "mlx_lm"

    # Restore original
    settings.apply_updates({"llm_backend": original_llm})
    assert settings.llm_backend == original_llm


@pytest.mark.asyncio
async def test_apply_updates_unknown_field(tmp_db: Database) -> None:
    """Test that apply_updates raises ValueError on unknown field."""
    settings = get_settings()

    with pytest.raises(ValueError, match="unknown settings fields"):
        settings.apply_updates({"bogus_field": 1})


@pytest.mark.asyncio
async def test_handle_update_settings_round_trip(
    tmp_db: Database, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test full IPC handler: UpdateSettingsRequest -> SettingsUpdated."""
    # Redirect persisted settings to tmp_path so the handler's save-on-update
    # side effect can't pollute the user's real ~/Library/Application Support.
    monkeypatch.setattr(
        "stenopad.config.settings.persisted_settings_path",
        lambda: tmp_path / "settings.json",
    )
    audit = AuditLogger(tmp_db)
    jobs = JobManager()

    settings = get_settings()
    original_live = settings.stt_engine_live

    responses: list[OutgoingMessage] = []

    async def send(msg: OutgoingMessage) -> None:
        responses.append(msg)

    request = UpdateSettingsRequest(updates={"stt_engine_live": "whisper"})
    await handle_update_settings(tmp_db, audit, request, send, jobs)

    assert len(responses) == 1
    response = responses[0]
    assert response.type == "settings_updated"
    assert hasattr(response, "applied")
    assert "stt_engine_live" in response.applied

    # Verify mutation persisted
    assert get_settings().stt_engine_live == "whisper"

    # Restore
    get_settings().apply_updates({"stt_engine_live": original_live})
    assert get_settings().stt_engine_live == original_live


@pytest.mark.asyncio
async def test_handle_update_settings_bad_field(tmp_db: Database) -> None:
    """Test that invalid field triggers error response."""
    audit = AuditLogger(tmp_db)
    jobs = JobManager()

    responses: list[OutgoingMessage] = []

    async def send(msg: OutgoingMessage) -> None:
        responses.append(msg)

    request = UpdateSettingsRequest(updates={"nonexistent_field": "foo"})
    await handle_update_settings(tmp_db, audit, request, send, jobs)

    assert len(responses) == 1
    response = responses[0]
    assert response.type == "error"
    assert hasattr(response, "error_code")
    assert response.error_code == "BAD_FIELD"
