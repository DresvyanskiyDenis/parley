from __future__ import annotations

import asyncio
from pathlib import Path

import click

from parley import __version__
from parley.config.paths import ensure_layout
from parley.sidecar import server
from parley.storage.db import Database


@click.group()
def main() -> None:
    """Parley - fully-local meeting recorder and transcriber."""
    pass


@main.command()
def version() -> None:
    """Print version information."""
    click.echo(f"Parley {__version__}")


@main.command()
def init() -> None:
    """Initialize the Parley database and directory structure."""
    layout = ensure_layout()
    db_path = layout["db"]

    async def setup() -> None:
        db = Database(db_path)
        await db.connect()
        await db.apply_schema()
        await db.close()

    asyncio.run(setup())
    click.echo(f"Initialized Parley at {layout['root']}")


@main.command()
@click.option(
    "--socket",
    type=click.Path(path_type=Path),
    envvar="PARLEY_SOCKET",
    help="Unix domain socket path",
)
def sidecar(socket: Path | None) -> None:
    """Start the Parley sidecar server."""
    ctx = click.Context(server.main)
    ctx.invoke(server.main, socket=socket)


if __name__ == "__main__":
    main()
