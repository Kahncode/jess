"""Carrying out what was offered: its blocks and their events, written as one change set."""

import uuid
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.jess_calendar import jess_calendar
from jess.commands.calendars.writing import write_events
from jess.commands.layer import Actor, Command, Executed
from jess.commands.planning.blocks import Placing
from jess.commands.planning.gathering import Gathered, task_block
from jess.commands.planning.moving import NoJessCalendarError
from jess.commands.planning.offers import OfferedMove, when
from jess.commands.planning.writing import (
    AllowedException,
    Changes,
    PlanOutdatedError,
    WritePlan,
    command_for,
    events_of,
)
from jess.commands.secrets.client import SecretsClient
from jess.commands.travel.following import queue_travel
from jess.solver.types import Block, Why


def changes_from(gathered: Gathered, moves: Sequence[OfferedMove]) -> Changes:
    """Raises `PlanOutdatedError` when a block isn't where the offer found it."""
    here = {each.id: each for each in (*gathered.movable, *gathered.staying)}
    added, moved, removed = [], [], []
    for each in moves:
        old = here.get(each.block_id) if each.block_id else None
        if each.block_id is not None and (old is None or when(task_block(old)) != each.was):
            raise PlanOutdatedError
        if each.now is None:
            if old is not None:
                removed.append(old)
            continue
        starts_at, ends_at = each.now.starts_at, each.now.ends_at
        block_id, event_id = (old.id, old.event_id) if old else (uuid.uuid7(), None)
        to = Placing(block_id, each.item_id, each.title, starts_at, ends_at, event_id)
        block = Block(task_id=each.item_id, starts_at=starts_at, ends_at=ends_at, why=Why.PRIORITY)
        if old is None:
            added.append((to, block))
        else:
            moved.append((old, to, block))
    return Changes(tuple(added), tuple(moved), tuple(removed))


def _as_it_is(command: WritePlan) -> Command[Any]:
    return command


async def write_changes(  # noqa: PLR0913 - the changes, and who asked
    session: AsyncSession,
    client: SecretsClient,
    changes: Changes,
    *,
    said: str,
    actor: Actor,
    now: datetime,
    exception: AllowedException | None = None,
    within: Callable[[WritePlan], Command[Any]] = _as_it_is,
) -> Executed[Any]:
    """`within`: the command that carries the plan's write, such as a card's answer: one change set, one undo."""
    if (calendar := await jess_calendar(session)) is None:
        raise NoJessCalendarError
    sent, events = await events_of(session, calendar, changes)
    command = command_for(None, changes, events, {}, exception, said=said)
    done = await write_events(session, client, sent, within(command), actor=actor, now=now)
    # The trips of the blocks as they are now
    await queue_travel(session, now)
    return done
