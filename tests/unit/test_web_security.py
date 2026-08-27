"""Unit tests for the localhost hardening rules.

These are the checks that stand between a listening socket on a laptop and
every page that laptop's browser visits, so each defence is tested on its own.
"""

from __future__ import annotations

from stenopad.web.security import OriginPolicy, mint_token

PORT = 8477


def make_policy(token: str = "secret-token") -> OriginPolicy:
    return OriginPolicy(token=token, port=PORT)


def test_mint_token_is_unguessable_and_unique() -> None:
    tokens = {mint_token() for _ in range(64)}
    assert len(tokens) == 64
    assert all(len(t) >= 32 for t in tokens)


def test_allowed_hosts_cover_every_loopback_spelling() -> None:
    policy = make_policy()
    assert policy.allowed_hosts == {f"127.0.0.1:{PORT}", f"localhost:{PORT}", f"[::1]:{PORT}"}


def test_rebinding_host_is_not_allowed() -> None:
    # The whole point of the allowlist: an attacker's domain can resolve to
    # 127.0.0.1, but the browser still sends their name in the Host header.
    policy = make_policy()
    assert "evil.example" not in policy.allowed_hosts
    assert f"evil.example:{PORT}" not in policy.allowed_hosts


def test_missing_origin_is_allowed() -> None:
    # Same-origin navigations omit Origin entirely; rejecting that would break
    # the app's own first page load.
    assert make_policy().check_origin(None) is True


def test_foreign_origin_is_rejected() -> None:
    policy = make_policy()
    assert policy.check_origin("http://evil.example") is False
    assert policy.check_origin(f"https://127.0.0.1:{PORT}") is False
    assert policy.check_origin(f"http://127.0.0.1:{PORT}") is True


def test_token_check_rejects_absent_and_wrong_values() -> None:
    policy = make_policy("secret-token")
    assert policy.check_token("secret-token") is True
    assert policy.check_token(None) is False
    assert policy.check_token("") is False
    assert policy.check_token("secret-toke") is False
    assert policy.check_token("secret-tokenX") is False
