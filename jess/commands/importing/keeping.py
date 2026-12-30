"""
What your yes to a part of an import makes (features §4b): tasks, and lines of how to work with you.

A task that is there already isn't added again, looked for once more now: it may have been added since the card. What came
from elsewhere is marked so for good, and its words never go into an item that is only yours.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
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
from jess.commands.items.common import OPEN_STATUSES, OriginKind, Preset, get_item
from jess.commands.items.create import CreateItem
from jess.commands.items.labels import LabelItem
from jess.commands.items.waiting import SetAside
from jess.commands.series import clock
from jess.commands.series.commands import OnSchedule, SetRepeat
from jess.commands.series.engine import home_zone
from jess.commands.wording import key_of
from jess.db.models import Item, Space


@dataclass
class Keeping:
    """One part, thing after thing: a project the first one makes, the next one finds."""

    session: AsyncSession
    # Not to look among: two rows of the same title are two tasks
    others: set[UUID] = field(default_factory=set)
    # What there was before, by title: read once for all of the part. And its projects, with those it makes
    _tasks: dict[str, list[OpenItem]] | None = None
    _projects: dict[str, UUID] = field(default_factory=dict)

    async def task(self, task: TaskBecomes, piece_id: UUID) -> UUID:
        there = task.same_as if task.same_as is not None and await self._is_open(task.same_as) else None
        await self._look()
        project_id = self._projects.get(key_of(task.project)) if task.project else None
        if there is None:
            there = self._same_title(task.title, project_id)
        if there is not None:
            await self._update(there, task)
            return there
        if task.project and project_id is None:
            project_id = await self._create(task.project, piece_id, None, preset=Preset.PROJECT)
            self._projects[key_of(task.project)] = project_id
        item_id = await self._create(task.title, piece_id, project_id, body=task.notes, **self._facets(task))
        for step in task.steps:
            await self._create(step, piece_id, item_id)
        if task.repeats is not None:
            today = clock.now().astimezone(await home_zone(self.session)).date()
            repeat = OnSchedule(rule=task.repeats, starts_on=task.due or today)
            await SetRepeat(item_id=item_id, repeat=repeat).apply(self.session)
        for label in task.labels:
            await LabelItem(item_id=item_id, name=label).apply(self.session)
        if task.someday:
            await SetAside(item_id=item_id).apply(self.session)
        return item_id

    async def _look(self) -> None:
        if self._tasks is not None:
            return
        self._tasks = {}
        for each in await open_items(self.session, without=self.others):
            if each.preset == Preset.PROJECT:
                self._projects.setdefault(key_of(each.title), each.id)
            else:
                self._tasks.setdefault(key_of(each.title), []).append(each)

    def _same_title(self, title: str, project_id: UUID | None) -> UUID | None:
        """In that project, if one is given."""
        found = (self._tasks or {}).get(key_of(title), []) if key_of(title) else []
        return next((each.id for each in found if project_id is None or each.parent_id == project_id), None)

    def _facets(self, task: TaskBecomes) -> dict[str, Any]:
        # A repeating one is due when its series says
        return {"priority": task.priority, "due": None if task.repeats else task.due}

    async def _is_open(self, item_id: UUID) -> bool:
        query = select(Item.id).where(Item.id == item_id, Item.status.in_(OPEN_STATUSES))
        return (await self.session.execute(query)).first() is not None

    async def _update(self, item_id: UUID, task: TaskBecomes) -> None:
        """What it lacks; what the source has now, when it came from there."""
        item = await get_item(self.session, item_id)
        given: dict[str, Any] = {name: value for name, value in self._facets(task).items() if value is not None}
        theirs = task.update and item.tainted
        if theirs:
            given["title"] = task.title
        else:
            given = {name: value for name, value in given.items() if getattr(item, name) is None}
        if given := {name: value for name, value in given.items() if getattr(item, name) != value}:
            await ChangeItem(item_id=item_id, **given).apply(self.session)
        if theirs and task.notes and task.notes != item.body:
            saved = SaveBody(item_id=item_id, body=task.notes, base_revision_id=item.body_revision_id)
            await saved.apply(self.session)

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
