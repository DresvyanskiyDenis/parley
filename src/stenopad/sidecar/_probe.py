"""Pure-import probe of every ML dependency in the bundle.

The handler runs no network, downloads no weights — it just attempts the
top-level imports. If PyInstaller missed a transitive data file or a native
extension, this fails immediately with the underlying error message, which
the smoke test surfaces and the build is rejected.
"""

from __future__ import annotations

import importlib
import logging
from typing import Any, Callable

from stenopad.models.messages import (
    OutgoingMessage,
    ProbeModelsRequest,
    ProbeModelsResult,
)

logger = logging.getLogger(__name__)


# Top-level modules that MUST import cleanly in the bundled binary for the
# corresponding "Download" button in Settings to have any chance of working.
# Listed in the order the user sees them on the Settings page.
PROBED_MODULES: list[str] = [
    # core Apple-Silicon array library — every mlx_* extension is dead without it
    "mlx",
    "mlx_whisper",
    "mlx_lm",
    "parakeet_mlx",
    "pyannote.audio",
    "gliner",
    # transitive deps that have historically been missed by --collect-all
    "torch",
    "torchaudio",
    "lightning_fabric",
    "pytorch_lightning",
    "certifi",
    # optional but useful — corp MITM proxy support
    "truststore",
]


async def handle_probe_models(
    request: ProbeModelsRequest,
    send: Callable[[OutgoingMessage], Any],
) -> None:
    modules: dict[str, dict[str, str | bool]] = {}
    all_ok = True

    for name in PROBED_MODULES:
        try:
            importlib.import_module(name)
            modules[name] = {"ok": True, "error": ""}
        except Exception as exc:  # noqa: BLE001 — we want every failure surfaced
            all_ok = False
            modules[name] = {
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
            }
            logger.warning("probe_models import failed module=%s err=%s", name, exc)

    await send(
        ProbeModelsResult(
            job_id=request.job_id,
            request_id=request.request_id,
            modules=modules,
            all_ok=all_ok,
        )
    )
