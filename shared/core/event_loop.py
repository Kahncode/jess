"""
The event loop every process runs on: a selector loop, on every OS.

psycopg's async mode does not support Windows' default loop (the proactor), so Jess uses the selector loop there, and
on Linux and macOS too, so that development and production run the same loop.
"""

import asyncio
from collections.abc import Coroutine
from typing import Any

# For uvicorn's `loop` option, an import path to a loop factory
UVICORN_LOOP = "asyncio:SelectorEventLoop"


def new_event_loop() -> asyncio.AbstractEventLoop:
    return asyncio.SelectorEventLoop()


def run[T](main: Coroutine[Any, Any, T]) -> T:
    """`asyncio.run` on the selector loop."""
    return asyncio.run(main, loop_factory=new_event_loop)
