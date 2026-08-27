"""A GUI app never sees ~/.zshenv.

The corporate TLS proxy presents a chain rooted in a CA that certifi does not
carry, so every HuggingFace call fails with "self-signed certificate in
certificate chain". The shell fix is SSL_CERT_FILE pointing at the corporate
bundle — but LaunchServices starts Stenopad.app with none of the shell's
environment, so the .app kept failing while the same code in a terminal worked.
"""

from __future__ import annotations

import os

import pytest

from stenopad.tls import configure_tls

BUNDLE_TEXT = "certificates go here"
BUNDLE_NAME = "allCAbundle.pem"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for var in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "STENOPAD_CA_BUNDLE"):
        monkeypatch.delenv(var, raising=False)


def test_finds_the_bundle_the_shell_would_have_used(tmp_path, monkeypatch):
    ca = tmp_path / ".ssl" / BUNDLE_NAME
    ca.parent.mkdir(parents=True)
    ca.write_text(BUNDLE_TEXT)
    monkeypatch.setenv("HOME", str(tmp_path))

    assert configure_tls() == ca
    assert os.environ["SSL_CERT_FILE"] == str(ca)
    assert os.environ["REQUESTS_CA_BUNDLE"] == str(ca)


def test_leaves_an_inherited_setting_alone(tmp_path, monkeypatch):
    """Launched from a terminal that already exported it — don't second-guess."""
    ca = tmp_path / "mine.crt"
    ca.write_text(BUNDLE_TEXT)
    monkeypatch.setenv("SSL_CERT_FILE", str(ca))
    monkeypatch.setenv("HOME", str(tmp_path))

    assert configure_tls() == ca


def test_drops_a_setting_that_points_at_nothing(tmp_path, monkeypatch):
    """A missing SSL_CERT_FILE aborts *every* Python TLS call with
    FileNotFoundError — worse than not setting it at all."""
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "gone.crt"))
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", str(tmp_path / "gone.crt"))
    monkeypatch.setenv("HOME", str(tmp_path))

    assert configure_tls() is None
    assert "SSL_CERT_FILE" not in os.environ
    assert "REQUESTS_CA_BUNDLE" not in os.environ


def test_an_explicit_override_wins(tmp_path, monkeypatch):
    ca = tmp_path / "explicit.crt"
    ca.write_text(BUNDLE_TEXT)
    default = tmp_path / ".ssl" / BUNDLE_NAME
    default.parent.mkdir(parents=True)
    default.write_text(BUNDLE_TEXT)
    monkeypatch.setenv("STENOPAD_CA_BUNDLE", str(ca))
    monkeypatch.setenv("HOME", str(tmp_path))

    assert configure_tls() == ca


def test_off_the_vpn_nothing_is_touched(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))

    assert configure_tls() is None
    assert "SSL_CERT_FILE" not in os.environ
