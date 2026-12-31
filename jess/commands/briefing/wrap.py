"""What the evening wrap says of the day (features §10, §12): what got done, what slipped, or that nothing was planned."""

from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.briefing.day import appointments
from jess.commands.briefing.evening import wrapped_day
from jess.commands.briefing.slipped import slipped_rows
from jess.commands.calendars.days import starts, zone_or_utc
from jess.commands.day.finished import read_finished
from jess.commands.day.views import read_day
from jess.commands.injection.origins import outside_items
from jess.commands.items.common import Status
from jess.commands.research.routine import held_by_a_limit
from jess.commands.routines.kinds import NoSettings, PartKind, PartRow, RowLink, register_part
from jess.commands.routines.shipped import quiet_when
from jess.commands.routines.spec import Shipped
from jess.commands.scheduling.spans import Span
from jess.db.item_models import Item

# How many you are asked how long they took, never all of them
MOST_ASKED = 3
_NOTHING = "Nothing planned, nothing done. The day was yours."


async def _day_of(session: AsyncSession, now: datetime) -> tuple[date, Span]:
    day, zone = await wrapped_day(session, now)
    return day, Span(starts(day, zone), max(now, starts(day + timedelta(days=1), zone)))


async def done(session: AsyncSession, _: NoSettings, now: datetime) -> list[PartRow]:
    """In the order they were finished."""
    span = (await _day_of(session, now))[1]
    finished = (await read_finished(session, span)).by_item
    query = select(Item).where(Item.id.in_(finished), Item.status != Status.DROPPED)
    items = sorted((await session.execute(query)).scalars(), key=lambda each: (finished[each.id].at, each.id))
    asked, outside = (
        _asked([each for each in items if not finished[each.id].by_jess]),
        await outside_items(session, finished),
    )
    return [
        PartRow(
            text=each.title,
            untrusted=each.id in outside,
            link=RowLink(to="item", id=str(each.id)),
            note="Done by me" if finished[each.id].by_jess else None,
            undo=finished[each.id].change_set_id if finished[each.id].by_jess else None,
            asks="took" if each.id in asked else None,
        )
        for each in items
    ]


def _asked(items: list[Item]) -> set[UUID]:
    """The longest, among those with an estimate to compare with. One that repeats isn't done as a task: it isn't asked."""
    sized = [each for each in items if each.status == Status.DONE and each.estimate_min and each.took is None]
    longest = sorted(sized, key=lambda each: (-(each.estimate_min or 0), each.id))
    many = min(MOST_ASKED, len(items) - 1)
    # "Two or three of them": with fewer than three done, one of them would be most of them
    return {each.id for each in longest[:many]} if len(items) >= MOST_ASKED else set()


async def slipped(session: AsyncSession, _: NoSettings, now: datetime) -> list[PartRow]:
    day, _span = await _day_of(session, now)
    return await slipped_rows(session, day, now)


async def empty_day(session: AsyncSession, now: datetime) -> str | None:
    """The wrap's one line, for a day with nothing planned and nothing done. None: there is more to say of it."""
    zone = await zone_or_utc(session)
    day, span = await _day_of(session, now)
    view = await read_day(session, day, zone)
    # What isn't known isn't nothing
    if view.tasks or appointments(view) or any(each.problem is not None for each in view.calendars):
        return None
    if (await read_finished(session, span)).by_item or await slipped_rows(session, day, now):
        return None
    if await held_by_a_limit(session, day + timedelta(days=1), zone):
        return None
    return _NOTHING


quiet_when(Shipped.WRAP, empty_day)
DONE = register_part(
    PartKind(
        "wrap.done",
        "Done",
        NoSettings,
        done,
        about="What got done, and how long some of it took",
        counted=("done", "done"),
    )
)
SLIPPED = register_part(
    PartKind(
        "wrap.slipped",
        "Slipped",
        NoSettings,
        slipped,
        about="What wasn't done in its time, and where it went",
        counted=("slipped", "slipped"),
    )
)
