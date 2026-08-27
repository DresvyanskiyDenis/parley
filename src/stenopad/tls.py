"""Make the bundled .app trust the corporate proxy's CA.

On the VPN, TLS is intercepted: huggingface.co is presented with a chain
rooted in a corporate CA that certifi does not carry, and every model download
dies with `[SSL: CERTIFICATE_VERIFY_FAILED] self-signed certificate in
certificate chain`.

The documented fix is `SSL_CERT_FILE` pointing at the CA bundle, exported from
`~/.zshenv` — which works in a terminal and does nothing for Stenopad.app,
because LaunchServices starts a GUI app with none of the shell's environment.
Hence this: find the same bundle the shell would have used, and set the same
two variables inside the process before anything opens a socket.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

_VARS = ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE")
# Where IT's bundle lives on a corporate Mac; NODE_EXTRA_CA_CERTS points here too.
_DEFAULT_BUNDLE = ".ssl/allCAbundle.pem"


def configure_tls() -> Path | None:
    """Point Python's TLS at a corporate CA bundle. Returns the bundle, if any.

    Does nothing when the environment already carries a usable setting, and
    nothing at all off the VPN — certifi stays in charge.
    """
    inherited = os.environ.get("SSL_CERT_FILE")
    if inherited:
        if Path(inherited).is_file():
            return Path(inherited)
        # A path that does not exist is worse than no path: httpx and requests
        # abort immediately with FileNotFoundError on *every* call, download or
        # not. Drop it rather than inherit a broken shell.
        log.warning("SSL_CERT_FILE points at a missing file (%s) — ignoring it", inherited)
        for var in _VARS:
            os.environ.pop(var, None)

    override = os.environ.get("STENOPAD_CA_BUNDLE")
    candidates = [Path(override)] if override else []
    candidates.append(Path(os.path.expanduser("~")) / _DEFAULT_BUNDLE)

    for candidate in candidates:
        if candidate.is_file():
            for var in _VARS:
                os.environ[var] = str(candidate)
            log.info("TLS: using the CA bundle at %s", candidate)
            return candidate
    return None
