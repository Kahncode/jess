"""When items are planned next, and in which of your windows, as the lists show and filter them (features §19b)."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.next_step import coming_times


class PlannedTimes(BaseModel):
    """An item's planned times to come: the first one, from when or only its day, and the windows they start in."""

    starts_at: datetime | None
    on_date: date | None
    window_ids: list[UUID]
    # The first one is today, where you are. The app works it out itself, since a list stays open
    today: bool = Field(exclude=True)


async def read_planned(session: AsyncSession, item_ids: Sequence[UUID] | None = None) -> dict[UUID, PlannedTimes]:
    """Those of these items, or of every item, that have a planned time to come."""
    times = await coming_times(session, item_ids)
    windows = await _windows_at(session, [each.starts_at for each in times if each.starts_at])
    found: dict[UUID, PlannedTimes] = {}
    for each in times:
        first = found.setdefault(
            each.item_id, PlannedTimes(starts_at=each.starts_at, on_date=each.on_date, window_ids=[], today=each.today)
        )
        first.window_ids.extend(id_ for id_ in windows.get(each.starts_at, ()) if id_ not in first.window_ids)
    return found


async def _windows_at(session: AsyncSession, moments: list[datetime]) -> dict[datetime | None, list[UUID]]:
    """The windows open at each moment; none while you have no time zone."""
    from jess.commands.scheduling.can_happen import Book  # noqa: PLC0415 - the rules use the items' commands
    from jess.commands.scheduling.inheritance import HoursRules  # noqa: PLC0415
    from jess.commands.scheduling.spans import Span  # noqa: PLC0415
    from jess.commands.scheduling.windows import list_windows  # noqa: PLC0415
    from jess.commands.zones import NoTimeZoneError, current_zone  # noqa: PLC0415

    if not moments or not (windows := await list_windows(session)):
        return {}
    try:
        zone = await current_zone(session)
    except NoTimeZoneError:
        return {}
    within = Span(min(moments), max(moments) + timedelta(minutes=1))
    book = Book(zone, windows, HoursRules(), [], within)
    found: dict[datetime | None, list[UUID]] = defaultdict(list)
    for window in windows:
        for span in book.asked.windows((window.id,)):
            for at in set(moments):
                if span.starts_at <= at < span.ends_at:
                    found[at].append(window.id)
    return found
