"""
Carrying out a reading, inside a command: the task, note or project it becomes, or the open one it is.

What you set beside it, a project, labels or a priority, always wins (D109), and what an item says already stays: a
reading only fills in what is empty, but for a due date said anew, and what you answered or changed since.

Words from outside never go into an item of yours, whose taint can't change (tech §1.3): they are kept as a note of
their own beside it.
"""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.details import (
    NoSpaceError,
    Placed,
    as_said,
    choose,
    more_of,
    news_of,
    noted_in,
    preset_of,
    still,
    takes_priority,
    where_and_when,
    with_whom,
)
from jess.commands.captures.matching import project_named, same_title
from jess.commands.captures.reading import PROJECT, Reading, What, note_of
from jess.commands.captures.sourced import chase_promise, link_said, remember
from jess.commands.captures.views import Outcome
from jess.commands.items.body import SaveBody
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import OPEN_STATUSES, OriginKind, Owner, Preset, get_item, subtree
from jess.commands.items.create import CreateItem
from jess.commands.items.labels import LabelItem, UnlabelItem
from jess.commands.items.lifecycle import Drop
from jess.commands.items.structure import ChangeParent
from jess.commands.planning.arriving import look_again
from jess.db.capture_models import Capture
from jess.db.models import Item, Label, Space

# What you gave since that replaces what the one there says
_YOURS = frozenset({"title", "owner", "due", "estimate_min", "mode"})


@dataclass
class Placing:
    """One capture's readings, carried out one after the other: a project the first one makes, the next one finds."""

    session: AsyncSession
    capture: Capture
    # How it was read before your answer or change, as its item was made
    before: Reading | None = None

    async def place(self, reading: Reading, candidate: UUID | None = None) -> Placed:
        """
        `candidate`: the item made for it already, as a line you typed has.

        With a question still open, the item stays a candidate, with what is clear of it. What a source led to is
        linked to where it was said.
        """
        if reading.is_fact:
            placed = Placed(Outcome.REMEMBERED, None, await remember(self.session, reading))
        else:
            placed = await self._place(reading, candidate)
        await link_said(self.session, reading, item_id=placed.item_id, page=placed.page, outcome=placed.outcome)
        return placed

    async def _place(self, reading: Reading, candidate: UUID | None) -> Placed:
        if not reading.is_clear:
            return Placed(Outcome.ASKED, await self._ask_about(reading, candidate))
        if reading.what is What.NOTHING:
            await self._drop(candidate)
            return Placed(Outcome.NOTHING, None)
        project_id = await self._project(reading)
        there = None if reading.is_apart else await self._there(reading, project_id, candidate)
        if there is not None and reading.what is What.NOTE and await self._is_only_yours(there):
            project_id = project_id or await self._home_of(there)
            there = await same_title(self.session, reading.title, project_id=project_id)
            there = None if there is None or await self._is_only_yours(there) else there
        if there is not None:
            await self._update(there, reading, project_id)
            await self._drop(candidate)
            return Placed(Outcome.MATCHED, there)
        if reading.what is What.PROJECT:
            reading = reading.model_copy(update={"estimate_min": None})
        item_id = await self._add(reading, project_id, candidate)
        await where_and_when(self.session, item_id, reading)
        await as_said(self.session, item_id, reading)
        if not self.capture.outside:
            await more_of(self.session, item_id, reading)
        return Placed(Outcome.ADDED, item_id)

    async def is_new(self, reading: Reading) -> bool:
        """Clear, in what there is, and nothing it may be or go into: adding it changes nothing else."""
        if not reading.is_clear or reading.same_as is not None or reading.new_project is not None:
            return False
        return await self._there(reading, await self._project(reading), None) is None

    async def space_of(self, reading: Reading) -> UUID:
        """The space it goes in, its project's first. Raises `NoSpaceError` while you have none."""
        if reading.source is not None and reading.same_as is not None and await self._is_open(reading.same_as):
            return (await get_item(self.session, reading.same_as)).space_id
        project_id = await self._project(reading.model_copy(update={"new_project": None}))
        return (await get_item(self.session, project_id)).space_id if project_id else await self._space()

    async def _ask_about(self, reading: Reading, candidate: UUID | None) -> UUID:
        """What is clear: its title, project, labels and due date. No length, so nothing can plan it."""
        yours = tuple(each for each in reading.yours if each != "estimate_min")
        unasked = {"estimate_min": None, "new_project": None, "what": What.TASK, "yours": yours}
        clear = reading.model_copy(update=unasked)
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

    async def _is_only_yours(self, item_id: UUID) -> bool:
        """What was added comes from outside, and that item doesn't."""
        return self.capture.outside and not (await get_item(self.session, item_id)).tainted

    async def _home_of(self, item_id: UUID) -> UUID | None:
        """Where a note about it goes: into the project itself, or beside the task."""
        item = await get_item(self.session, item_id)
        return item.id if item.preset == Preset.PROJECT else item.parent_id

    async def _is_open(self, item_id: UUID) -> bool:
        query = select(Item.id).where(Item.id == item_id, Item.status.in_(OPEN_STATUSES))
        return (await self.session.execute(query)).first() is not None

    async def _project(self, reading: Reading) -> UUID | None:
        """
        The one you typed first, then the one it named, then a new one, once however many things go in it.

        One you gave since, in its review, comes before the one you typed. So does the one a topic of a source is
        about: what you added a file with is for the topics that match none.
        """
        typed = None if PROJECT & set(reading.yours) else self.capture.project_id
        first = (typed, reading.project_id) if reading.source is None else (reading.project_id, typed)
        for each in first:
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
            preset=preset_of(reading),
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

    def _fresh(self, reading: Reading) -> set[str]:
        """What you gave in this answer or change: what an earlier one gave is on its item, and may be changed since."""
        was = self.before
        given = set(reading.yours)
        return {n for n in given if was is None or n not in was.yours or getattr(was, n) != getattr(reading, n)}

    async def _fill(self, item_id: UUID, reading: Reading, project_id: UUID | None) -> None:
        """What you just gave, then what is empty, on the item made for it."""
        item, fresh = await get_item(self.session, item_id), self._fresh(reading)
        given: dict[str, Any] = {name: getattr(reading, name) for name in ("due", "estimate_min", "mode")}
        values = {
            name: value
            for name, value in given.items()
            if name in fresh or (value is not None and getattr(item, name) is None)
        }
        if self.capture.priority is not None and item.priority is None and takes_priority(item):
            values["priority"] = self.capture.priority
        # Any other title than Jess's is yours, and stays
        called = None if self.before is None else self.before.title
        if "title" in fresh or item.title in {self.capture.text, called}:
            values["title"] = reading.title
        if item.preset == Preset.TASK and reading.what is What.PROJECT:
            values["preset"] = Preset.PROJECT
        if "owner" in fresh or (item.owner == Owner.YOU and reading.owner is not Owner.YOU):
            values["owner"] = reading.owner
        moves = bool(PROJECT & fresh) or (project_id is not None and item.parent_id is None)
        if moves and project_id not in {item.parent_id, item_id}:
            await ChangeParent(item_id=item_id, parent_id=project_id).apply(self.session)
        if values:
            await ChangeItem(item_id=item_id, **values).apply(self.session)
        if reading.notes and not item.body:
            await self._save(item, reading.notes)
        if self.before is not None and "label_ids" in fresh:
            gone = [each for each in self.before.label_ids if each not in {*self.capture.label_ids, *reading.label_ids}]
            for label_id in await still(self.session, Label, gone):
                await UnlabelItem(item_id=item_id, label_id=label_id).apply(self.session)
        await self._label(item_id, reading)

    async def _update(self, item_id: UUID, reading: Reading, project_id: UUID | None) -> None:
        """The one there is: a due date said anew, what it lacks, and what you set beside it or gave since."""
        item, yours = await get_item(self.session, item_id), set(reading.yours)
        values: dict[str, Any] = {}
        if reading.what is not What.NOTE:
            values = {name: getattr(reading, name) for name in _YOURS & yours} | news_of(item, reading)
            if self.capture.priority is not None and takes_priority(item):
                values["priority"] = self.capture.priority
            await with_whom(self.session, item_id, reading)
        if values := {name: value for name, value in values.items() if value != getattr(item, name)}:
            await ChangeItem(item_id=item_id, **values).apply(self.session)
        await self._move(item, reading, project_id)
        if reading.source is not None:
            # Its link has the words: they never go into the item
            await chase_promise(self.session, item, reading)
        elif noted := noted_in(reading, item):
            if await self._is_only_yours(item_id):
                await self.place(note_of(noted, about=item_id))
            elif noted not in item.body:
                await self._save(item, f"{item.body.rstrip()}\n\n{noted}".strip())
        await self._label(item_id, reading)
        await choose(self.session, item_id, reading)

    async def _move(self, item: Item, reading: Reading, project_id: UUID | None) -> None:
        """
        Into the project you typed or gave, unless one is in the other already, under a part of it too.

        News from a source moves nothing: the project its file was added with isn't said of each task in it.
        """
        given = bool(PROJECT & set(reading.yours))
        typed = reading.source is None and project_id is not None and project_id == self.capture.project_id
        if item.preset == Preset.PROJECT or not (given or typed):
            return
        if project_id is not None:
            for around, inside in ((project_id, item.id), (item.id, project_id)):
                query = select(Item.id).where(Item.id == inside, Item.id.in_(subtree(around)))
                if (await self.session.execute(query)).first() is not None:
                    return
        if project_id != item.parent_id:
            await ChangeParent(item_id=item.id, parent_id=project_id).apply(self.session)

    async def _save(self, item: Item, body: str) -> None:
        saved = SaveBody(item_id=item.id, body=body, base_revision_id=item.body_revision_id)
        await saved.apply(self.session)

    async def _label(self, item_id: UUID, reading: Reading) -> None:
        wanted = dict.fromkeys((*self.capture.label_ids, *reading.label_ids))
        for label_id in await still(self.session, Label, wanted):
            await LabelItem(item_id=item_id, label_id=label_id).apply(self.session)

    async def _drop(self, item_id: UUID | None) -> None:
        if item_id is not None and await self._is_open(item_id):
            await Drop(item_id=item_id).apply(self.session)
