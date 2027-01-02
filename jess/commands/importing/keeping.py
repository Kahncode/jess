"""
What your yes to a part of an import makes (features §4b): tasks, and lines of how to work with you.

A task that is there already isn't added again, looked for once more now: it may have been added since the card. What came
from elsewhere is marked so for good, and its words never go into an item that is only yours.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.agreement.texts import read_text
from jess.commands.agreement.working import SaveWorking
from jess.commands.captures.details import NoSpaceError
from jess.commands.captures.matching import OpenItem, open_items
from jess.commands.importing.becoming import RuleBecomes, TaskBecomes
from jess.commands.items.body import SaveBody
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import OPEN_STATUSES, OriginKind, Preset, Status, get_item
from jess.commands.items.create import CreateItem
from jess.commands.items.labels import LabelItem
from jess.commands.items.structure import ChangeParent
from jess.commands.items.waiting import SetAside
from jess.commands.series import clock
from jess.commands.series.commands import OnSchedule, SetRepeat
from jess.commands.series.engine import Kind, active_series
from jess.commands.wording import key_of
from jess.commands.zones import current_zone
from jess.db.models import Item, Series, Space


@dataclass
class Keeping:
    """One part, thing after thing: a project the first one makes, the next one finds."""

    session: AsyncSession
    # Not to look among: two rows of the same title are two tasks
    others: set[UUID] = field(default_factory=set)
    # What there was before, by title: read once for all of the part. And its projects, with those it makes
    _tasks: dict[str, list[OpenItem]] | None = None
    _projects: dict[str, UUID] = field(default_factory=dict)

    async def task(self, task: TaskBecomes, piece_ids: Sequence[UUID]) -> list[UUID]:
        """The item of each piece: the first is the task's, the others are those of its last steps."""
        item_id = task.same_as if task.same_as is not None and await self._is_open(task.same_as) else None
        await self._look()
        if item_id is None and not task.another:
            item_id = self._same_title(task)
        if item_id is not None:
            await self._update(item_id, task, piece_ids[0])
        else:
            project_id = await self._project(task, piece_ids[0])
            facets = {"priority": task.priority, "due": None if task.repeats else task.due}
            item_id = await self._create(task.title, piece_ids[0], project_id, body=task.notes, **facets)
            if task.repeats is not None:
                await self._repeat(item_id, task.repeats, task.due)
            if task.someday:
                await SetAside(item_id=item_id).apply(self.session)
        for label in task.labels:
            await LabelItem(item_id=item_id, name=label).apply(self.session)
        steps = await self._steps(item_id, task.steps, piece_ids[0])
        return [item_id, *steps[len(steps) - len(piece_ids) + 1 :]]

    async def _project(self, task: TaskBecomes, piece_id: UUID) -> UUID | None:
        """The one of that name, made when there is none."""
        if not task.project:
            return None
        key = key_of(task.project)
        if key not in self._projects:
            self._projects[key] = await self._create(task.project, piece_id, None, preset=Preset.PROJECT)
        return self._projects[key]

    async def _repeat(self, item_id: UUID, rule: str, on: date | None) -> None:
        today = clock.now().astimezone(await current_zone(self.session)).date()
        await SetRepeat(item_id=item_id, repeat=OnSchedule(rule=rule, starts_on=on or today)).apply(self.session)

    async def _steps(self, item_id: UUID, steps: Sequence[str], piece_id: UUID) -> list[UUID]:
        """The item of each step, those there are left as they are, done or not."""
        if not steps:
            return []
        query = select(Item.title, Item.id).where(Item.parent_id == item_id).order_by(Item.id.desc())
        there = {key_of(each.title): each.id for each in await self.session.execute(query)}
        found = []
        for step in steps:
            # Two of the same name are two steps
            step_id = there.pop(key_of(step), None)
            found.append(step_id or await self._create(step, piece_id, item_id))
        return found

    async def _look(self) -> None:
        if self._tasks is not None:
            return
        self._tasks = {}
        for each in await open_items(self.session, without=self.others):
            if each.preset == Preset.PROJECT:
                self._projects.setdefault(key_of(each.title), each.id)
            else:
                self._tasks.setdefault(key_of(each.title), []).append(each)

    def _same_title(self, task: TaskBecomes) -> UUID | None:
        """In its project, when it has one: in a project that isn't there yet, there is none."""
        found = (self._tasks or {}).get(key_of(task.title), []) if key_of(task.title) else []
        if not task.project:
            return next((each.id for each in found), None)
        project_id = self._projects.get(key_of(task.project))
        return next((each.id for each in found if project_id is not None and each.parent_id == project_id), None)

    async def _is_open(self, item_id: UUID) -> bool:
        query = select(Item.id).where(Item.id == item_id, Item.status.in_(OPEN_STATUSES))
        return (await self.session.execute(query)).first() is not None

    async def _update(self, item_id: UUID, task: TaskBecomes, piece_id: UUID) -> None:
        """What it lacks; what the source has now, when it came from there. What the source has no more stays."""
        item, series = await get_item(self.session, item_id), await active_series(self.session, item_id)
        theirs = task.update and item.tainted
        given: dict[str, Any] = {"priority": task.priority}
        if task.repeats is None and series is None:
            given["due"] = task.due
        given = {name: value for name, value in given.items() if value is not None}
        if theirs:
            given["title"] = task.title
            if item.status == Status.PAUSED and not task.someday:
                given["status"] = Status.NOT_STARTED
        else:
            given = {name: value for name, value in given.items() if getattr(item, name) is None}
        if task.repeats is not None and (series is None or theirs):
            await self._repeat_again(item, series, task.repeats, task.due if theirs else item.due or task.due)
            if item.due is not None:
                given["due"] = None
        if given := {name: value for name, value in given.items() if getattr(item, name) != value}:
            await ChangeItem(item_id=item_id, **given).apply(self.session)
        if task.notes and task.notes != item.body and (theirs or not item.body):
            saved = SaveBody(item_id=item_id, body=task.notes, base_revision_id=item.body_revision_id)
            await saved.apply(self.session)
        await self._move(item, task, piece_id, theirs=theirs)
        if theirs and task.someday and item.status != Status.PAUSED:
            await SetAside(item_id=item_id).apply(self.session)

    async def _repeat_again(self, item: Item, series: Series | None, rule: str, on: date | None) -> None:
        if series is None:
            await self._repeat(item.id, rule, on or item.due)
        elif series.kind == Kind.SCHEDULE and (series.rule != rule or on not in {None, series.starts_on}):
            # Its times and its zone are yours: the source says nothing of them
            kept = {name: getattr(series, name) for name in ("times", "zone_mode", "time_zone", "if_missed")}
            repeat = OnSchedule.model_validate({"rule": rule, "starts_on": on or series.starts_on} | kept)
            await SetRepeat(item_id=item.id, repeat=repeat).apply(self.session)

    async def _move(self, item: Item, task: TaskBecomes, piece_id: UUID, *, theirs: bool) -> None:
        """Into its project. A step stays in its task."""
        if not task.project:
            return
        if item.parent_id is not None:
            above = await get_item(self.session, item.parent_id)
            if not theirs or above.preset != Preset.PROJECT:
                return
        project_id = await self._project(task, piece_id)
        if project_id != item.parent_id:
            await ChangeParent(item_id=item.id, parent_id=project_id).apply(self.session)

    async def _create(self, title: str, piece_id: UUID, parent_id: UUID | None, **given: Any) -> UUID:  # noqa: ANN401
        where: dict[str, Any] = {"parent_id": parent_id} if parent_id else {"space_id": await first_space(self.session)}
        origin: dict[str, Any] = {"origin_kind": OriginKind.IMPORT, "origin_ref": piece_id, "tainted": True}
        return (await CreateItem(title=title, **where, **origin, **given).apply(self.session)).value.id


async def first_space(session: AsyncSession) -> UUID:
    first = (await session.execute(select(Space.id).order_by(Space.id).limit(1))).scalar_one_or_none()
    if first is None:
        raise NoSpaceError
    return first


async def keep_rules(session: AsyncSession, rules: Sequence[RuleBecomes]) -> None:
    """
    Your page with these lines at its end. Saving it is what offers a strict one as a schedule rule.

    Refused, as any save, when the page would be too long.
    """
    if not rules:
        return
    now = await read_text(session, None)
    there = set(now.lines())
    texts = {"together": now.together, "judging": now.judging}
    for page, text in texts.items():
        new = [each.line for each in rules if each.page == page and " ".join(each.line.split()) not in there]
        texts[page] = "\n".join(each for each in (text.rstrip(), *dict.fromkeys(new)) if each)
    await SaveWorking(together=texts["together"], judging=texts["judging"], base_revision_id=now.revision_id).apply(
        session
    )
