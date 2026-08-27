"""Shared fixtures for E2E tests."""

from __future__ import annotations

import os
from pathlib import Path

import pytest


@pytest.fixture
def isolated_data_dir(tmp_path: Path) -> Path:
    """Create an isolated data directory for the sidecar subprocess."""
    data_dir = tmp_path / "stenopad_data"
    data_dir.mkdir()
    return data_dir


@pytest.fixture
def mock_env(isolated_data_dir: Path) -> dict[str, str]:
    """Environment variables for mock mode subprocess."""
    return {
        **os.environ,
        "STENOPAD_DATA_DIR": str(isolated_data_dir),
        "PYTHONUNBUFFERED": "1",
    }
