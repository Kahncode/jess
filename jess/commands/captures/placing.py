"""
Carrying out a reading, inside a command: the task, note or project it becomes, or the open one it is.

What you set beside it, a project, labels or a priority, always wins (D109), and what an item says already stays: a
reading only fills in what is empty, but for a due date said anew.
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.captures.matching import project_named, same_title
from jess.commands.captures.reading import Reading, What
from jess.commands.captures.views import Outcome
from jess.commands.items.body import SaveBody
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import OPEN_STATUSES, OriginKind, Owner, Preset, get_item
from jess.commands.items.create import CreateItem
from jess.commands.items.labels import LabelItem
from jess.commands.items.lifecycle import Drop
from jess.commands.items.structure import ChangeParent
from jess.commands.items.waiting import SetAside, SetWaiting
from jess.commands.layer import CommandError
from jess.commands.objectives.commands import ChooseForWeek
from jess.commands.objectives.weeks import in_formats
from jess.commands.places.commands import NewPlace, SetPlace
from jess.commands.places.views import PlaceSource
from jess.commands.planning.arriving import look_again
from jess.commands.scheduling.item_hours import ItemHours, SetItemHours
from jess.commands.series import clock
from jess.commands.settings import read_settings
from jess.db.capture_models import Capture
from jess.db.models import Item, Label, Place, Space
from jess.db.scheduling_models import Window

# When to chase what you wait for, when nothing was said
_CHASE = timedelta(days=7)
_NEAR = timedelta(days=3)


class NoSpaceError(CommandError):
    code = "no_space"

    def __init__(self) -> None:
        super().__init__("You have no space yet for me to put this in")


@dataclass(frozen=True)
class Placed:
    outcome: Outcome
    item_id: UUID | None


@dataclass
class Placing:
    """One capture's readings, carried out one after the other: a project the first one makes, the next one finds."""

    session: AsyncSession
    capture: Capture
    # What Jess called the item before your answer: any other title is yours, and stays
    called: str | None = None

    async def place(self, reading: Reading, candidate: UUID | None = None, *, apart: bool = False) -> Placed:
        """
        `candidate`: the item made for it already, as a line you typed has. `apart`: you said it is another one.

        With a question still open, the item stays a candidate, with what is clear of it.
        """
        if not reading.is_clear:
            return Placed(Outcome.ASKED, await self._ask_about(reading, candidate))
        if reading.what is What.NOTHING:
            await self._drop(candidate)
            return Placed(Outcome.NOTHING, None)
        project_id = await self._project(reading)
        there = None if apart else await self._there(reading, project_id, candidate)
        if there is not None:
            await self._update(there, reading)
            await self._drop(candidate)
            return Placed(Outcome.MATCHED, there)
        if reading.what is What.PROJECT:
            reading = reading.model_copy(update={"estimate_min": None})
        item_id = await self._add(reading, project_id, candidate)
        await self._where_and_when(item_id, reading)
        await self._as_said(item_id, reading)
        return Placed(Outcome.ADDED, item_id)

    async def _ask_about(self, reading: Reading, candidate: UUID | None) -> UUID:
        """What is clear: its title, project, labels and due date. No length, so nothing can plan it."""
        clear = reading.model_copy(update={"estimate_min": None, "new_project": None, "what": What.TASK})
        project_id = await self._project(clear)
        if candidate is not None:
            await self._fill(candidate, clear, project_id)
            return candidate
        # A candidate from outside has no priority until you say what it is (features §3)
        item_id = await self._create(clear, project_id, priority=not self.capture.outside)
        await self.session.execute(update(Item).where(Item.id == item_id).values(state="candidate"))
        return item_id

    async def _there(self, reading: Reading, project_id: UUID | None, candidate: UUID | None) -> UUID | None:
        """The open item it is: as the model said, or by its very title. A note goes with what it is about."""
        if reading.same_as is not None and await self._is_open(reading.same_as) and reading.same_as != candidate:
            return reading.same_as
        if reading.what is What.NOTE:
            return project_id
        if reading.what is What.PROJECT:
            return await project_named(self.session, reading.title)
        without = () if candidate is None else (candidate,)
        return await same_title(self.session, reading.title, project_id=project_id, without=without)

    async def _is_open(self, item_id: UUID) -> bool:
        query = select(Item.id).where(Item.id == item_id, Item.status.in_(OPEN_STATUSES))
        return (await self.session.execute(query)).first() is not None

    async def _project(self, reading: Reading) -> UUID | None:
        """Yours first, then the one it named, then a new one, once however many things go in it."""
        for each in (self.capture.project_id, reading.project_id):
            if each is not None and await self._is_open(each):
                return each
        if reading.new_project is None or reading.what is What.PROJECT:
            return None
        if (known := await project_named(self.session, reading.new_project)) is not None:
            return known
        new = CreateItem(
            title=reading.new_project, preset=Preset.PROJECT, space_id=await self._space(), **self._origin()
        )
        return (await new.apply(self.session)).value.id

    async def _space(self) -> UUID:
        spaces = list((await self.session.execute(select(Space.id).order_by(Space.id))).scalars())
        if not spaces:
            raise NoSpaceError
        said = self.capture.space_id
        return said if said is not None and said in spaces else spaces[0]

    def _origin(self) -> dict[str, Any]:
        kind = OriginKind.EXTRACTED if self.capture.outside else OriginKind.YOU
        return {"origin_kind": kind, "origin_ref": self.capture.id, "tainted": self.capture.outside}

    async def _add(self, reading: Reading, project_id: UUID | None, candidate: UUID | None) -> UUID:
        if candidate is None:
            return await self._create(reading, project_id)
        await self.session.execute(update(Item).where(Item.id == candidate).values(state="active"))
        await self._fill(candidate, reading, project_id)
        await look_again(self.session, candidate)
        return candidate

    async def _create(self, reading: Reading, project_id: UUID | None, *, priority: bool = True) -> UUID:
        where = {"parent_id": project_id} if project_id else {"space_id": await self._space()}
        new = CreateItem(
            title=reading.title,
            preset=_preset(reading),
            body=reading.notes,
            owner=reading.owner,
            due=reading.due,
            estimate_min=reading.estimate_min,
            mode=reading.mode,
            priority=self.capture.priority if priority else None,  # pyright: ignore[reportArgumentType] - checked
            **where,
            **self._origin(),
        )
        item_id = (await new.apply(self.session)).value.id
        await self._label(item_id, reading)
        return item_id

    async def _fill(self, item_id: UUID, reading: Reading, project_id: UUID | None) -> None:
        """What is empty, on the item made for it."""
        item = await get_item(self.session, item_id)
        given: dict[str, Any] = {name: getattr(reading, name) for name in ("due", "estimate_min", "mode")}
        values = {name: value for name, value in given.items() if value is not None and getattr(item, name) is None}
        if self.capture.priority is not None and item.priority is None:
            values["priority"] = self.capture.priority
        if item.title in {self.capture.text, self.called}:
            values["title"] = reading.title
        if item.preset == Preset.TASK and reading.what is What.PROJECT:
            values["preset"] = Preset.PROJECT
        if item.owner == Owner.YOU and reading.owner is not Owner.YOU:
            values["owner"] = reading.owner
        if project_id is not None and item.parent_id is None and project_id != item_id:
            await ChangeParent(item_id=item_id, parent_id=project_id).apply(self.session)
        if values:
            await ChangeItem(item_id=item_id, **values).apply(self.session)
        if reading.notes and not item.body:
            await SaveBody(item_id=item_id, body=reading.notes, base_revision_id=item.body_revision_id).apply(
                self.session
            )
        await self._label(item_id, reading)

    async def _update(self, item_id: UUID, reading: Reading) -> None:
        """The one there is: a due date said anew, what it lacks, and what you set beside it."""
        item = await get_item(self.session, item_id)
        values: dict[str, Any] = {}
        if reading.what is not What.NOTE:
            if reading.due is not None and reading.due != item.due:
                values["due"] = reading.due
            for name in ("estimate_min", "mode"):
                if getattr(item, name) is None and getattr(reading, name) is not None:
                    values[name] = getattr(reading, name)
            if self.capture.priority is not None:
                values["priority"] = self.capture.priority
        if item.state == "candidate" and item.tainted:
            values.pop("priority", None)
        if values:
            await ChangeItem(item_id=item_id, **values).apply(self.session)
        noted = reading.notes or (reading.title if reading.what is What.NOTE else "")
        if noted and noted not in item.body:
            body = f"{item.body.rstrip()}\n\n{noted}".strip()
            await SaveBody(item_id=item_id, body=body, base_revision_id=item.body_revision_id).apply(self.session)
        await self._label(item_id, reading)
        await self._choose(item_id, reading)

    async def _label(self, item_id: UUID, reading: Reading) -> None:
        wanted = dict.fromkeys((*self.capture.label_ids, *reading.label_ids))
        for label_id in await _still(self.session, Label, wanted):
            await LabelItem(item_id=item_id, label_id=label_id).apply(self.session)

    async def _where_and_when(self, item_id: UUID, reading: Reading) -> None:
        session, item = self.session, await get_item(self.session, item_id)
        if item.place_id is None:
            home = (await read_settings(session)).home_place if reading.at_home else None
            if reading.place_id is not None and await _still(session, Place, (reading.place_id,)):
                await ChangeItem(item_id=item_id, place_id=reading.place_id).apply(session)
            elif home is not None:
                place = NewPlace(source=PlaceSource.HOME, address=home)
                await SetPlace(item_id=item_id, place=place).apply(session)
            elif reading.address is not None:
                place = NewPlace(source=PlaceSource.TYPED, address=reading.address)
                await SetPlace(item_id=item_id, place=place).apply(session)
        if windows := await _still(session, Window, reading.window_ids):
            await SetItemHours(item_id=item_id, hours=ItemHours(windows=tuple(windows))).apply(session)
        await self._choose(item_id, reading)

    async def _choose(self, item_id: UUID, reading: Reading) -> None:
        """Said to be for this week: it is one of the week's objectives, which is what lets it be placed (D111)."""
        if reading.for_this_week and reading.what in {What.TASK, What.PROJECT}:
            today = clock.now().astimezone(await zone_or_utc(self.session)).date()
            week = await in_formats(self.session, today - _NEAR)
            await ChooseForWeek(item_ids=(item_id,), week=week).apply(self.session)

    async def _as_said(self, item_id: UUID, reading: Reading) -> None:
        if reading.what in {What.SOMEDAY, What.NOTE}:
            await SetAside(item_id=item_id).apply(self.session)
        elif reading.what is What.WAITING and reading.wait is not None:
            wait, chase_on = reading.wait, reading.wait.chase_on or (clock.now() + _CHASE).date()
            await SetWaiting(item_id=item_id, who=wait.who, what=wait.what, chase_on=chase_on).apply(self.session)

    async def _drop(self, item_id: UUID | None) -> None:
        if item_id is not None and await self._is_open(item_id):
            await Drop(item_id=item_id).apply(self.session)


def _preset(reading: Reading) -> Preset:
    return Preset.PROJECT if reading.what is What.PROJECT else Preset.TASK


async def _still(session: AsyncSession, table: Any, ids: Collection[UUID]) -> list[UUID]:  # noqa: ANN401 - a model
    """Those of the ids that still exist, in their order."""
    there = set((await session.execute(select(table.id).where(table.id.in_(ids)))).scalars())
    return [each for each in ids if each in there]
