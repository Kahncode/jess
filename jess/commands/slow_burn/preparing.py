"""
Jess's part in what you never get to (features §11, D196): each week, the best candidates are looked at for work.

The look is that of any task (`jess.commands.work_offers`): what you allow begins, the rest is offered, and what you
refused is left alone. Only when it is looked at is decided here: Sundays at 03:00 at home, once for each time it went
quiet, so that what Jess prepared is there at the weekly review.
"""

from collections.abc import Mapping
from datetime import datetime, time

from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.first import try_first
from jess.commands.item_work.holding import read_known
from jess.commands.models.places import NEEDS_PLACE
from jess.commands.runs.registry import Kept, Outcome, Routine, RunResult, register_kept
from jess.commands.slow_burn.finding import never_got_to
from jess.commands.tidying.routine import next_sunday
from jess.commands.work_offers.states import look_at_never_got_to, may_have_offers
from jess.commands.zones import zone_or_utc
from jess.db.item_models import Item
from jess.db.models import Space
from jess.db.time_models import Run
from jess.db.work_offer_models import WorkLook, WorkOffer

NAME = "slow_burn.prepare"
LABEL = "the look at what you never get to"
_AT = time(3)
MOST_A_WEEK = 3


async def prepare(session: AsyncSession) -> int:
    """Have the best candidates looked at: each itself, or its next step. How many."""
    since = {(each.step or each.item).id: each.since for each in await never_got_to(session)}
    if not since:
        return 0
    offered = exists().where(WorkOffer.item_id == Item.id, WorkOffer.state.in_(("waiting", "open"))).correlate(Item)
    query = select(Item.id, WorkLook.never_at).outerjoin(WorkLook, WorkLook.item_id == Item.id)
    query = query.outerjoin(Run, Run.id == WorkLook.run_id).where(Item.id.in_(since), may_have_offers(), ~offered)
    query = query.where(or_(Run.id.is_(None), Run.status != "running"))
    looked_at = {row.id: row.never_at for row in await session.execute(query)}
    known = await read_known(session, list(looked_at))
    due = [
        each
        for each, quiet_since in since.items()
        if each in looked_at
        and ((last := looked_at[each]) is None or last < quiet_since)
        and known.held_by(each) is None
    ][:MOST_A_WEEK]
    if due:
        await look_at_never_got_to(session, due)
    return len(due)


async def _script(session: AsyncSession) -> Outcome:
    if not (number := await prepare(session)):
        return Outcome(result=RunResult.SILENT, output="Nothing new that you never get to")
    tasks = "one task" if number == 1 else f"{number} tasks"
    return Outcome(result=RunResult.PROGRESS, output=f"Looking at what I could do for {tasks} you never get to")


async def the_routine(session: AsyncSession) -> Routine:
    zone = await zone_or_utc(session)

    def next_time(after: datetime) -> datetime:
        return next_sunday(after, zone, _AT)

    return Routine(name=NAME, label=LABEL, script=_script, next_time=next_time, needs=(NEEDS_PLACE,))


async def _read(session: AsyncSession) -> Mapping[str, Routine]:
    return {NAME: await the_routine(session)}


register_kept(Kept(prefix=NAME, read=_read, gone=LABEL))


async def turn_on(session: AsyncSession, now: datetime) -> None:
    """Once there is something of yours in a space it is on for. Turned off afterwards, it stays off."""
    some = select(Item.id).join(Space, Space.id == Item.space_id).where(Space.slow_burn).limit(1)
    if await session.scalar(some) is not None and await NEEDS_PLACE.present(session):
        await try_first(session, await the_routine(session), now)
