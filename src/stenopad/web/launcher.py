"""`stenopad-web` — start the local server and open the app in a browser.

This is the whole distribution story. There is no bundle to sign, no DMG to
staple, no Gatekeeper quarantine to strip: `uv run stenopad-web` and a tab
opens.
"""

from __future__ import annotations

import asyncio
import socket
import webbrowser

import click
import uvicorn

from stenopad.logging_setup import configure_logging
from stenopad.tls import configure_tls
from stenopad.web.app import SPA_DIR, create_app
from stenopad.web.security import mint_token

DEFAULT_PORT = 8477
HOST = "127.0.0.1"  # never 0.0.0.0 — see security.py


def find_free_port(preferred: int, attempts: int = 20) -> int:
    """Take `preferred` if it is free, else the next free port above it.

    A stable default port means the browser keeps the tab's history, saved
    zoom and site settings between runs; drifting to a random port every
    launch loses all three.
    """
    for candidate in range(preferred, preferred + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind((HOST, candidate))
            except OSError:
                continue
            return candidate
    raise SystemExit(
        f"No free port in {preferred}–{preferred + attempts - 1}. "
        "Pass --port to choose one explicitly."
    )


@click.command()
@click.option("--port", type=int, default=DEFAULT_PORT, show_default=True, help="Preferred port.")
@click.option("--no-browser", is_flag=True, help="Start the server without opening a tab.")
@click.option("--log-level", default="warning", show_default=True, help="uvicorn log level.")
def main(port: int, no_browser: bool, log_level: str) -> None:
    if not SPA_DIR.is_dir():
        raise SystemExit(
            f"Frontend not built — {SPA_DIR} is missing.\n"
            "Run `make web` (or `cd web && pnpm install && pnpm build`) first."
        )

    # Before the first thing that can fail: a bundle launched from Finder has
    # stderr on /dev/null, so the file handler is the only record there is.
    log_path = configure_logging()
    # LaunchServices gives a GUI app none of the shell's environment, so the
    # corporate CA bundle that ~/.zshenv exports has to be found in-process or
    # every HuggingFace call fails TLS verification on the VPN.
    configure_tls()

    chosen = find_free_port(port)
    token = mint_token()
    app = create_app(token=token, port=chosen)
    url = f"http://{HOST}:{chosen}/?t={token}"

    async def run() -> None:
        server = uvicorn.Server(
            uvicorn.Config(app, host=HOST, port=chosen, log_level=log_level, access_log=False)
        )
        serve_task = asyncio.create_task(server.serve())
        # Opening the browser before uvicorn is listening produces a
        # connection-refused page that users reload by hand. Wait for the
        # startup flag instead of sleeping a guessed interval.
        while not server.started and not serve_task.done():
            await asyncio.sleep(0.05)
        if serve_task.done():
            await serve_task
            return
        click.echo(f"Stenopad is running at {url}")
        click.echo(f"Log: {log_path}")
        if not no_browser:
            webbrowser.open(url)
        await serve_task

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
