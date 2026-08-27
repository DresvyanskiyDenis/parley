"""Localhost hardening.

A listening socket on a developer's laptop is reachable by every page that
laptop's browser visits. Three independent defences, none of which is
sufficient alone:

1. **Bind to 127.0.0.1** — nothing off-machine can reach us at all.
2. **Host-header allowlist** — defeats DNS rebinding, where an attacker's
   domain resolves to 127.0.0.1 so their page becomes same-origin with us.
   The browser sends `Host: evil.example`, which is not in the allowlist.
3. **Per-session bearer token** — a random secret minted at launch and handed
   to the browser in the URL the launcher opens. A drive-by page can issue
   requests but cannot read our responses (no CORS headers are ever emitted)
   and cannot guess the token.

WebSocket upgrades additionally check `Origin`, because CORS does not apply
to WebSockets and a hostile page *can* open one cross-origin.
"""

from __future__ import annotations

import hmac
import secrets

from fastapi import HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response
from starlette.types import ASGIApp

TOKEN_QUERY_PARAM = "t"
TOKEN_HEADER = "x-stenopad-token"


def mint_token() -> str:
    """A fresh 256-bit session token. Never persisted, never logged."""
    return secrets.token_urlsafe(32)


class OriginPolicy:
    """The rules, with no ASGI machinery attached.

    Kept separate from the middleware because WebSocket upgrades never pass
    through `BaseHTTPMiddleware` — the socket handler has to run the same
    checks by hand, and both paths must consult one source of truth.
    """

    def __init__(self, *, token: str, port: int) -> None:
        self._token = token
        self.allowed_hosts = frozenset({f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"})
        self.allowed_origins = frozenset(f"http://{host}" for host in self.allowed_hosts)

    def check_origin(self, origin: str | None) -> bool:
        """A missing Origin is fine (same-origin navigations omit it); a
        present one must be ours."""
        return origin is None or origin in self.allowed_origins

    def check_token(self, candidate: str | None) -> bool:
        return candidate is not None and hmac.compare_digest(candidate, self._token)


class LocalhostGuard(BaseHTTPMiddleware):
    """Applies `OriginPolicy` to every HTTP request."""

    def __init__(self, app: ASGIApp, *, policy: OriginPolicy) -> None:
        super().__init__(app)
        self._policy = policy

    async def dispatch(self, request: Request, call_next):  # type: ignore[no-untyped-def]
        host = request.headers.get("host")
        if host not in self._policy.allowed_hosts:
            # DNS-rebinding attempt, or someone reaching us by another name.
            return Response("Forbidden host", status_code=status.HTTP_403_FORBIDDEN)

        if not self._policy.check_origin(request.headers.get("origin")):
            return Response("Forbidden origin", status_code=status.HTTP_403_FORBIDDEN)

        response = await call_next(request)
        # Belt and braces: never let a response be read cross-origin, and keep
        # the token out of Referer headers if the page ever links outwards.
        response.headers["referrer-policy"] = "no-referrer"
        response.headers["x-content-type-options"] = "nosniff"
        return response


def require_token(request: Request, policy: OriginPolicy) -> None:
    """Authorise an HTTP request; raises 401 when the token is absent/wrong."""
    candidate = request.headers.get(TOKEN_HEADER) or request.query_params.get(TOKEN_QUERY_PARAM)
    if not policy.check_token(candidate):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Bad or missing token")
