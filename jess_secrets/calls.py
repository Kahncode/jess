"""Several calls to the bucket at once, a few at a time."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence

_AT_ONCE = 8


async def at_once[T](calls: Sequence[Callable[[], Awaitable[T]]]) -> list[T]:
    """Each call's answer, a few calls at a time. The first that fails stops the others."""
    slots = asyncio.Semaphore(_AT_ONCE)

    async def one(call: Callable[[], Awaitable[T]]) -> T:
        async with slots:
            return await call()

    try:
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(one(call)) for call in calls]
    except ExceptionGroup as errors:
        raise errors.exceptions[0] from None
    return [task.result() for task in tasks]
