"""Tests for config.paths module."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import pytest

from stenopad.config.paths import app_support_dir, ensure_layout, short_socket_path


@pytest.mark.asyncio
async def test_app_support_dir_uses_platformdirs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """app_support_dir returns platformdirs user_data_dir."""
    mock_data_dir = tmp_path / "mock_data"
    monkeypatch.setattr(
        "stenopad.config.paths.platformdirs.user_data_dir", Mock(return_value=str(mock_data_dir))
    )
    result = app_support_dir()
    assert result == mock_data_dir


@pytest.mark.asyncio
async def test_ensure_layout_creates_dirs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """ensure_layout creates all required directories."""
    root = tmp_path / "stenopad_root"
    monkeypatch.setattr(
        "stenopad.config.paths.platformdirs.user_data_dir", Mock(return_value=str(root))
    )
    layout = ensure_layout()
    assert layout["root"].exists()
    assert layout["audio"].exists()
    assert layout["transcripts"].exists()
    assert layout["summaries"].exists()
    assert layout["prompts"].exists()
    assert layout["models"].exists()
    assert layout["logs"].exists()


@pytest.mark.asyncio
async def test_ensure_layout_db_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """ensure_layout returns correct DB path."""
    root = tmp_path / "stenopad_root"
    monkeypatch.setattr(
        "stenopad.config.paths.platformdirs.user_data_dir", Mock(return_value=str(root))
    )
    layout = ensure_layout()
    assert layout["db"] == root / "stenopad.sqlite"
    # DB file itself is not created, only dirs
    assert not layout["db"].exists()


@pytest.mark.asyncio
async def test_ensure_layout_idempotent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """ensure_layout can be called multiple times safely."""
    root = tmp_path / "stenopad_root"
    monkeypatch.setattr(
        "stenopad.config.paths.platformdirs.user_data_dir", Mock(return_value=str(root))
    )
    layout1 = ensure_layout()
    layout2 = ensure_layout()
    assert layout1["root"] == layout2["root"]
    assert layout1["audio"].exists()


@pytest.mark.asyncio
async def test_short_socket_path_in_tmp() -> None:
    """short_socket_path returns path in /tmp."""
    sock_path = short_socket_path()
    assert sock_path.parent == Path("/tmp")
    assert "stenopad" in sock_path.name
    assert sock_path.suffix == ".sock"


@pytest.mark.asyncio
async def test_short_socket_path_unique() -> None:
    """Each call to short_socket_path returns unique path."""
    path1 = short_socket_path()
    path2 = short_socket_path()
    assert path1 != path2
