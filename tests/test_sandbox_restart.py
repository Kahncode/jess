"""The sandbox's nightly restart: when it is due, and that it waits for the runs going on (tech §1.6)."""

import asyncio
from datetime import UTC, datetime, timedelta, timezone

import pytest

from jess_sandbox.places import Places
from jess_sandbox.service import next_restart, until_restart

_WITHIN_SECONDS = 5


@pytest.mark.parametrize(
    ("now", "due"),
    [
        (datetime(2027, 3, 1, 4, 59, 59, tzinfo=UTC), datetime(2027, 3, 1, 5, tzinfo=UTC)),
        (datetime(2027, 3, 1, 5, tzinfo=UTC), datetime(2027, 3, 2, 5, tzinfo=UTC)),
        (datetime(2027, 3, 1, 5, 0, 1, tzinfo=UTC), datetime(2027, 3, 2, 5, tzinfo=UTC)),
        # Already the next day there, 16:00 on the first in UTC
        (datetime(2027, 3, 2, 1, tzinfo=timezone(timedelta(hours=9))), datetime(2027, 3, 2, 5, tzinfo=UTC)),
    ],
    ids=["before", "at", "after", "another zone"],
)
def test_the_next_restart_is_the_first_five_o_clock_utc_to_come(now: datetime, due: datetime) -> None:
    assert next_restart(now) == due


async def test_a_restart_that_is_due_waits_for_the_run_going_on() -> None:
    places, looks = Places(2), asyncio.Queue[None]()

    async def until_next_look() -> None:
        looks.put_nowait(None)
        await asyncio.sleep(0)

    async with asyncio.timeout(_WITHIN_SECONDS):
        async with places.one(for_chat=False):
            restart = asyncio.create_task(until_restart(places, datetime(2020, 3, 1, 5, tzinfo=UTC), until_next_look))
            for _ in range(3):
                await looks.get()
            assert not restart.done()
        await restart
