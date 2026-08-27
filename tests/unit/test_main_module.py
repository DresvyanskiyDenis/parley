"""Tests for __main__ module."""

from __future__ import annotations

import subprocess

import pytest


@pytest.mark.asyncio
async def test_main_module_help() -> None:
    """Running python -m parley --help works."""
    result = subprocess.run(
        ["python", "-m", "parley", "--help"], capture_output=True, text=True, check=True
    )
    assert result.returncode == 0
    assert "Parley" in result.stdout


@pytest.mark.asyncio
async def test_main_module_version() -> None:
    """Running python -m parley version works."""
    result = subprocess.run(
        ["python", "-m", "parley", "version"], capture_output=True, text=True, check=True
    )
    assert result.returncode == 0
    assert "Parley" in result.stdout
