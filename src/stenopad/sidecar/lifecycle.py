from __future__ import annotations

import asyncio
import signal
from pathlib import Path

from stenopad.storage.db import Database


def setup_signal_handlers(loop: asyncio.AbstractEventLoop, shutdown_event: asyncio.Event) -> None:
    """Setup signal handlers for graceful shutdown."""

    def signal_handler(sig: int) -> None:
        loop.call_soon_threadsafe(shutdown_event.set)

    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda s, f: signal_handler(s))


async def graceful_shutdown(
    server: asyncio.Server, db: Database, socket_path: Path, timeout: float = 10.0
) -> None:
    """Gracefully shutdown the server."""
    server.close()
    try:
        await asyncio.wait_for(server.wait_closed(), timeout=timeout)
    except asyncio.TimeoutError:
        pass
    await db.close()
    if socket_path.exists():
        socket_path.unlink()
