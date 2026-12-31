"""Your named windows (features §7): parts of your week, such as work hours, each in a time-zone mode (tech §3.10)."""

import uuid
from typing import Annotated, Self
from uuid import UUID

from psycopg.errors import UniqueViolation
from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator
from sqlalchemy import delete, exists, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.commands.scheduling.hours import Hours, WeeklyRange, read_hours, refuse, remove_hours, save_hours
from jess.commands.series.engine import ZoneMode
from jess.commands.settings import TimeZone
from jess.db.scheduling_models import RuleWindow, Window
from jess.db.user import require_user

WindowName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class NewWindow(BaseModel):
    """A window as you give it: its hours follow you, unless they are fixed in a time zone."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    name: WindowName
    hours: Hours
    zone_mode: ZoneMode = ZoneMode.FOLLOWS_ME
    # The zone of a fixed window, and only of one
    time_zone: TimeZone | None = None
    # For work: your routines that follow your hours take from it when work ends
    work: bool = False

    @model_validator(mode="after")
    def _zone_given_when_fixed(self) -> Self:
        if (self.zone_mode == ZoneMode.FIXED) != (self.time_zone is not None):
            refuse("zone_of_fixed", "A fixed window has a time zone of its own, and only a fixed one")
        return self


class WindowView(BaseModel):
    id: UUID
    name: str
    zone_mode: ZoneMode
    time_zone: str | None
    work: bool
    hours: Hours


class WindowNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such window")


class WindowNameTakenError(CommandError):
    code = "window_name_taken"

    def __init__(self, name: str) -> None:
        super().__init__(f'There is a window named "{name}" already')


class WindowInUseError(CommandError):
    code = "window_in_use"

    def __init__(self, name: str) -> None:
        super().__init__(f'Some of your rules use the window "{name}": change them first')


async def list_windows(session: AsyncSession) -> list[WindowView]:
    """Every window, the oldest first."""
    rows = await session.execute(select(Window).order_by(Window.id).execution_options(populate_existing=True))
    hours = await read_hours(session, "window_id")
    return [
        WindowView(
            id=row.id,
            name=row.name,
            zone_mode=ZoneMode(row.zone_mode),
            time_zone=row.time_zone,
            work=row.work,
            hours=hours[row.id],
        )
        for row in rows.scalars()
    ]


async def get_window(session: AsyncSession, window_id: UUID) -> Window:
    """The window, locked until the transaction ends."""
    query = select(Window).where(Window.id == window_id).with_for_update().execution_options(populate_existing=True)
    if (window := (await session.execute(query)).scalar_one_or_none()) is None:
        raise WindowNotFoundError
    return window


async def write_window(session: AsyncSession, new: NewWindow, window_id: UUID | None = None) -> WindowView:
    """Add a window, or write one over the window there is."""
    values = new.model_dump(include={"name", "zone_mode", "time_zone", "work"})
    try:
        if window_id is None:
            window_id = uuid.uuid7()
            await session.execute(insert(Window).values(id=window_id, user_id=await require_user(session), **values))
        else:
            await session.execute(update(Window).where(Window.id == window_id).values(**values))
    except IntegrityError as error:
        if isinstance(error.orig, UniqueViolation):
            raise WindowNameTakenError(new.name) from error
        raise
    await save_hours(session, "window_id", window_id, new.hours)
    return WindowView(id=window_id, **new.model_dump())


def _every(days: range, starts: str, ends: str) -> Hours:
    return Hours(weekly=tuple(WeeklyRange.model_validate({"day": day, "starts": starts, "ends": ends}) for day in days))


class AddWindow(Command[WindowView], NewWindow):
    command = "windows.add"

    async def apply(self, session: AsyncSession) -> Done[WindowView]:
        new = NewWindow.model_validate(self.model_dump())
        return Done(f'Added the window "{self.name}"', await write_window(session, new))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(name="Mornings", hours=_every(range(5), "07:00", "09:00"))


class ChangeWindow(Command[WindowView]):
    """The window as it is from now: its name, time zone and hours are all replaced."""

    command = "windows.change"
    window_id: UUID
    window: NewWindow

    async def apply(self, session: AsyncSession) -> Done[WindowView]:
        await get_window(session, self.window_id)
        view = await write_window(session, self.window, self.window_id)
        return Done(f'Changed the window "{view.name}"', view)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        new = NewWindow(name="Evenings", hours=_every(range(7), "18:30", "21:30"))
        window = (await execute(session, AddWindow(**new.model_dump()), actor=Actor.YOU)).value
        hours = Hours.model_validate(
            {
                "weekly": [
                    {"day": 0, "starts": "18:30", "ends": "21:30"},
                    {"day": 4, "starts": "20:00", "ends": "00:00"},
                ],
                "dates": [{"on": "2027-01-04"}, {"on": "2027-01-05", "ranges": [{"starts": "17:00", "ends": "19:00"}]}],
            }
        )
        fixed = NewWindow(name="Late", hours=hours, zone_mode=ZoneMode.FIXED, time_zone="Asia/Tokyo")
        return cls(window_id=window.id, window=fixed)


class RemoveWindow(Command[None]):
    """Refused while a rule uses it, so no rule ever loses its hours unseen."""

    command = "windows.remove"
    window_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        window = await get_window(session, self.window_id)
        if (await session.execute(select(exists().where(RuleWindow.window_id == window.id)))).scalar_one():
            raise WindowInUseError(window.name)
        await remove_hours(session, "window_id", window.id)
        await session.execute(delete(Window).where(Window.id == window.id))
        return Done(f'Removed the window "{window.name}"', None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        new = AddWindow(name="Lunch", hours=_every(range(5), "12:00", "13:00"))
        return cls(window_id=(await execute(session, new, actor=Actor.YOU)).value.id)
