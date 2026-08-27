"""Tests for sidecar lifecycle helpers."""

from __future__ import annotations


import pytest

from stenopad.sidecar.lifecycle import setup_signal_handlers


@pytest.mark.asyncio
async def test_setup_signal_handlers_registers_sigterm_sigint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """setup_signal_handlers registers SIGTERM and SIGINT."""
    import asyncio
    import signal

    loop = asyncio.get_running_loop()
    shutdown_event = asyncio.Event()

    signal_calls = []

    def mock_signal(sig: int, handler) -> None:
        signal_calls.append(sig)

    monkeypatch.setattr("signal.signal", mock_signal)

    setup_signal_handlers(loop, shutdown_event)

    assert signal.SIGTERM in signal_calls
    assert signal.SIGINT in signal_calls
