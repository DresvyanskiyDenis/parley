"""One thread, one MLX call at a time.

MLX cannot be driven from several threads at once. Two concurrent
`parakeet.transcribe` calls SIGSEGV the interpreter (verified: exit 139); the
survivable form of the same race is

    RuntimeError: There is no Stream(cpu, N) in current thread

which is what the live-transcript loop produced on *every* window, because the
dispatcher runs each protocol message as its own task and one
`transcribe_window` overlapped the next. The recording still worked and the
final pass still worked — only the live text never appeared.

`asyncio.to_thread` is the wrong tool here: it hands work to the default
executor, whose whole point is running several things at once. Everything that
touches MLX goes through `run_mlx` instead, which owns a single worker thread.
Serialising costs nothing — the GPU was never running two of these in
parallel, it was crashing while trying.
"""

from __future__ import annotations

import asyncio
import functools
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, TypeVar

_T = TypeVar("_T")

# Never shut down: the process holds loaded weights on this thread for its
# whole life, and a second executor would reintroduce the race it exists to
# prevent.
_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mlx")


async def run_mlx(fn: Callable[..., _T], *args: Any, **kwargs: Any) -> _T:
    """Run one MLX call on the dedicated thread, awaiting its turn."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_EXECUTOR, functools.partial(fn, *args, **kwargs))
