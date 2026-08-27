"""Tests for CLI module."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

import pytest
from click.testing import CliRunner

from stenopad.cli import init, main, sidecar, version


@pytest.mark.asyncio
async def test_main_help() -> None:
    """Main command --help exits 0 and lists subcommands."""
    runner = CliRunner()
    result = runner.invoke(main, ["--help"])
    assert result.exit_code == 0
    assert "Stenopad" in result.output
    assert "version" in result.output
    assert "init" in result.output
    assert "sidecar" in result.output


@pytest.mark.asyncio
async def test_version_command() -> None:
    """Version command prints version."""
    runner = CliRunner()
    result = runner.invoke(version)
    assert result.exit_code == 0
    assert "Stenopad" in result.output


def test_init_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Init command creates DB and directory structure."""
    root = tmp_path / "stenopad_test"
    root.mkdir()
    mock_layout = {
        "root": root,
        "audio": root / "audio",
        "transcripts": root / "transcripts",
        "summaries": root / "summaries",
        "prompts": root / "prompts",
        "models": root / "models",
        "logs": root / "logs",
        "db": root / "stenopad.sqlite",
    }
    monkeypatch.setattr("stenopad.cli.ensure_layout", Mock(return_value=mock_layout))

    runner = CliRunner()
    result = runner.invoke(init)
    assert result.exit_code == 0
    assert "Initialized" in result.output


@pytest.mark.asyncio
async def test_init_help() -> None:
    """Init command --help exits 0."""
    runner = CliRunner()
    result = runner.invoke(init, ["--help"])
    assert result.exit_code == 0
    assert "Initialize" in result.output


@pytest.mark.asyncio
async def test_sidecar_help() -> None:
    """Sidecar command --help exits 0."""
    runner = CliRunner()
    result = runner.invoke(sidecar, ["--help"])
    assert result.exit_code == 0
    assert "sidecar" in result.output.lower()


@pytest.mark.asyncio
async def test_version_help() -> None:
    """Version command --help exits 0."""
    runner = CliRunner()
    result = runner.invoke(version, ["--help"])
    assert result.exit_code == 0
