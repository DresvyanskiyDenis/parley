"""The app must leave a trace of its own failures.

Nothing configured logging before this, so every `logger.warning` in the
codebase went to the root logger's last-resort stderr handler — and a bundle
launched from Finder has stderr wired to /dev/null. A model load could fail
with a real exception and leave the user nothing to read but a guess.
"""

from __future__ import annotations

import logging

import pytest

from stenopad.logging_setup import configure_logging


@pytest.fixture(autouse=True)
def _detach_handlers():
    """The root logger is process-global; each test gets a clean one."""
    root = logging.getLogger()
    before = list(root.handlers)
    yield
    for handler in list(root.handlers):
        if handler not in before:
            handler.close()
            root.removeHandler(handler)


def test_writes_a_log_file_under_the_app_logs_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("STENOPAD_DATA_DIR", str(tmp_path))
    path = configure_logging()

    logging.getLogger("stenopad.test").warning("something went wrong")
    for handler in logging.getLogger().handlers:
        handler.flush()

    assert path.parent == tmp_path / "logs"
    assert "something went wrong" in path.read_text()


def test_records_the_traceback_not_just_the_message(tmp_path, monkeypatch):
    monkeypatch.setenv("STENOPAD_DATA_DIR", str(tmp_path))
    path = configure_logging()

    try:
        raise RuntimeError("the real cause")
    except RuntimeError:
        logging.getLogger("stenopad.test").warning("load failed", exc_info=True)
    for handler in logging.getLogger().handlers:
        handler.flush()

    text = path.read_text()
    assert "RuntimeError: the real cause" in text
    assert "Traceback" in text


def test_is_idempotent(tmp_path, monkeypatch):
    """Called from both the launcher and the sidecar entry point — a second
    call must not double every line."""
    monkeypatch.setenv("STENOPAD_DATA_DIR", str(tmp_path))
    configure_logging()
    path = configure_logging()

    logging.getLogger("stenopad.test").warning("once")
    for handler in logging.getLogger().handlers:
        handler.flush()

    assert path.read_text().count("once") == 1
