"""Tests for __main__ module."""

from __future__ import annotations

import subprocess

import pytest


@pytest.mark.asyncio
async def test_main_module_help() -> None:
    """Running python -m stenopad --help works."""
    result = subprocess.run(
        ["python", "-m", "stenopad", "--help"], capture_output=True, text=True, check=True
    )
    assert result.returncode == 0
    assert "Stenopad" in result.stdout


@pytest.mark.asyncio
async def test_main_module_version() -> None:
    """Running python -m stenopad version works."""
    result = subprocess.run(
        ["python", "-m", "stenopad", "version"], capture_output=True, text=True, check=True
    )
    assert result.returncode == 0
    assert "Stenopad" in result.stdout
