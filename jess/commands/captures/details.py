"""Where, when and in what state a new item is, as its reading says: the last part of placing it (`placing`)."""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.captures.reading import Reading, What
from jess.commands.captures.views import Outcome
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import Preset, get_item
from jess.commands.items.waiting import SetAside, SetWaiting
from jess.commands.layer import CommandError
from jess.commands.learning.areas import note_area
from jess.commands.objectives.commands import ChooseForWeek
from jess.commands.objectives.weeks import in_formats
from jess.commands.people.items import SetItemPeople
from jess.commands.places.commands import NewPlace, SetPlace
from jess.commands.places.views import PlaceSource
from jess.commands.scheduling.item_hours import ItemHours, SetItemHours
from jess.commands.series import clock
from jess.commands.settings import read_settings
from jess.db.models import Item, ItemPerson, Person, Place
from jess.db.scheduling_models import Window

# When to chase what you wait for, when nothing was said
CHASE = timedelta(days=7)
_NEAR = timedelta(days=3)


class NoSpaceError(CommandError):
    code = "no_space"

    def __init__(self) -> None:
        super().__init__("You have no space yet for me to put this in")


@dataclass(frozen=True)
class Placed:
    outcome: Outcome
    item_id: UUID | None
    # Of the brain, for a fact
    page: str | None = None


async def still(session: AsyncSession, table: Any, ids: Collection[UUID]) -> list[UUID]:  # noqa: ANN401 - a model
    """Those of the ids that still exist, in their order."""
    there = set((await session.execute(select(table.id).where(table.id.in_(ids)))).scalars())
    return [each for each in ids if each in there]


async def where_and_when(session: AsyncSession, item_id: UUID, reading: Reading) -> None:
    item = await get_item(session, item_id)
    if item.place_id is None:
        home = (await read_settings(session)).home_place if reading.at_home else None
        if reading.place_id is not None and await still(session, Place, (reading.place_id,)):
            await ChangeItem(item_id=item_id, place_id=reading.place_id).apply(session)
        elif home is not None:
            place = NewPlace(source=PlaceSource.HOME, address=home)
            await SetPlace(item_id=item_id, place=place).apply(session)
        elif reading.address is not None:
            place = NewPlace(source=PlaceSource.TYPED, address=reading.address)
            await SetPlace(item_id=item_id, place=place).apply(session)
    if windows := await still(session, Window, reading.window_ids):
        await SetItemHours(item_id=item_id, hours=ItemHours(windows=tuple(windows))).apply(session)
    await with_whom(session, item_id, reading)
    await choose(session, item_id, reading)


async def with_whom(session: AsyncSession, item_id: UUID, reading: Reading) -> None:
    """The people it names, unless it is with someone already, and whether it needs to reach them."""
    there = select(exists().where(ItemPerson.item_id == item_id))
    if (await session.execute(there)).scalar_one():
        if "reach_people" in reading.yours:
            await ChangeItem(item_id=item_id, reach_people=reading.reach_people).apply(session)
    elif people := await still(session, Person, reading.person_ids):
        named = SetItemPeople(item_id=item_id, person_ids=tuple(people), reach_people=reading.reach_people)
        await named.apply(session)


async def choose(session: AsyncSession, item_id: UUID, reading: Reading) -> None:
    """Said to be for this week: it is one of the week's objectives, which is what lets it be placed (D111)."""
    if reading.for_this_week and reading.what in {What.TASK, What.PROJECT}:
        today = clock.now().astimezone(await zone_or_utc(session)).date()
        week = await in_formats(session, today - _NEAR)
        await ChooseForWeek(item_ids=(item_id,), week=week).apply(session)


async def as_said(session: AsyncSession, item_id: UUID, reading: Reading) -> None:
    if reading.what in {What.SOMEDAY, What.NOTE}:
        await SetAside(item_id=item_id).apply(session)
    elif reading.what is What.WAITING and reading.wait is not None:
        wait, chase_on = reading.wait, reading.wait.chase_on or (clock.now() + CHASE).date()
        await SetWaiting(item_id=item_id, who=wait.who, what=wait.what, chase_on=chase_on).apply(session)


async def more_of(session: AsyncSession, item_id: UUID, reading: Reading) -> None:
    """What Jess does by itself with something of yours: note its area, and split it when it is several sessions."""
    from jess.commands.learning.split_run import queue_split  # noqa: PLC0415 - it reads what is added

    if reading.area is not None and reading.what is not What.NOTE:
        await note_area(session, item_id, reading.area)
    if reading.several_sessions and reading.what in {What.TASK, What.PROJECT}:
        await queue_split(session, item_id)


def preset_of(reading: Reading) -> Preset:
    return Preset.PROJECT if reading.what is What.PROJECT else Preset.TASK


def news_of(item: Item, reading: Reading) -> dict[str, Any]:
    """A due day said anew, and what the item lacks."""
    given = {name: getattr(reading, name) for name in ("estimate_min", "mode") if getattr(item, name) is None}
    return {name: value for name, value in (given | {"due": reading.due}).items() if value is not None}


def takes_priority(item: Item) -> bool:
    """A candidate from outside has none until you say what it is (features §3)."""
    return not (item.state == "candidate" and item.tainted)


def noted_in(reading: Reading, item: Item) -> str:
    """What to write in the notes of the one there is. A note's title is what it says, and its notes the details."""
    if reading.what is not What.NOTE or reading.title in reading.notes or reading.title == item.title:
        return reading.notes.strip()
    return f"{reading.title}\n\n{reading.notes}".strip()
