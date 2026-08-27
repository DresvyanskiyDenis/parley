from __future__ import annotations

import asyncio
from pathlib import Path

import click

from stenopad import __version__
from stenopad.config.paths import ensure_layout
from stenopad.sidecar import server
from stenopad.storage.db import Database


@click.group()
def main() -> None:
    """Stenopad - fully-local meeting recorder and transcriber."""
    pass


@main.command()
def version() -> None:
    """Print version information."""
    click.echo(f"Stenopad {__version__}")


@main.command()
def init() -> None:
    """Initialize the Stenopad database and directory structure."""
    layout = ensure_layout()
    db_path = layout["db"]

    async def setup() -> None:
        db = Database(db_path)
        await db.connect()
        await db.apply_schema()
        await db.close()

    asyncio.run(setup())
    click.echo(f"Initialized Stenopad at {layout['root']}")


@main.command()
@click.option(
    "--socket",
    type=click.Path(path_type=Path),
    envvar="STENOPAD_SOCKET",
    help="Unix domain socket path",
)
def sidecar(socket: Path | None) -> None:
    """Start the Stenopad sidecar server."""
    ctx = click.Context(server.main)
    ctx.invoke(server.main, socket=socket)


if __name__ == "__main__":
    main()
