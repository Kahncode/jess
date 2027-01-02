"""The next step: the first open item under one that nothing holds, the same on each read, or why there is none."""

from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import pytest
from httpx2 import AsyncClient
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Preset, Priority
from jess.commands.items.lifecycle import Complete, Drop
from jess.commands.items.links import Link, LinkKind
from jess.commands.items.read import read_item
from jess.commands.items.waiting import SetAside, SetWaiting
from jess.commands.layer import Actor, ChangeSetRow, recording
from jess.db.database import Database
from jess.db.planning_models import PlannedBlock
from jess.db.user import require_user
from jess.tools.loaded import loaded_in
from tests.items import item, run, space

type Ids = dict[str, UUID]
type Arrange = Callable[[AsyncSession, Ids], Awaitable[Any]]


async def planned(session: AsyncSession, item_id: UUID, starts_at: datetime) -> None:
    async with recording(session, ChangeSetRow(actor=Actor.JESS, summary="Planned")):
        values = {"id": uuid7(), "user_id": await require_user(session), "item_id": item_id, "kind": "work"}
        await session.execute(
            insert(PlannedBlock).values(**values, starts_at=starts_at, ends_at=starts_at + timedelta(hours=1))
        )


async def wait(session: AsyncSession, item_id: UUID, who: str, chase_on: date = date(2027, 1, 8)) -> None:
    await run(session, SetWaiting(item_id=item_id, who=who, what="An answer", chase_on=chase_on))


async def block(session: AsyncSession, first: UUID, then: UUID) -> None:
    await run(session, Link(kind=LinkKind.BLOCKS, from_item_id=first, to_item_id=then))


async def _nothing(session: AsyncSession, ids: Ids) -> None:
    pass


async def _later_priority(session: AsyncSession, ids: Ids) -> None:
    await item(session, "Urgent", parent_id=ids["Part"], priority=Priority.URGENT)


async def _planned_first(session: AsyncSession, ids: Ids) -> None:
    now = datetime.now(UTC)
    await _later_priority(session, ids)
    await planned(session, ids["Second"], now + timedelta(days=2))
    # A time that passed plans nothing
    await planned(session, ids["Deep"], now - timedelta(days=2))


async def _first_waits(session: AsyncSession, ids: Ids) -> None:
    await wait(session, ids["First"], "Marta")


async def _first_blocked(session: AsyncSession, ids: Ids) -> None:
    await block(session, ids["Second"], ids["First"])


async def _blocker_done(session: AsyncSession, ids: Ids) -> None:
    await block(session, ids["Second"], ids["First"])
    await run(session, Complete(item_id=ids["Second"]))


async def _project_after_its_own(session: AsyncSession, ids: Ids) -> None:
    """What a project waits for in itself holds nothing else in it."""
    await block(session, ids["Second"], ids["Project"])


async def _part_held(session: AsyncSession, ids: Ids) -> None:
    """What is in something held is held with it."""
    await block(session, ids["Second"], ids["Part"])
    for title in ("First", "Second"):
        await run(session, SetAside(item_id=ids[title]))


async def _all_wait(session: AsyncSession, ids: Ids) -> None:
    await wait(session, ids["First"], "Marta", date(2027, 1, 8))
    await wait(session, ids["Second"], "Paul", date(2027, 1, 5))
    await wait(session, ids["Part"], "Marta", date(2027, 1, 4))


async def _all_after(session: AsyncSession, ids: Ids) -> None:
    other = (await item(session, "Get the permit", space_id=ids["work"])).id
    for title in ("First", "Second", "Part"):
        await block(session, other, ids[title])


async def _all_aside(session: AsyncSession, ids: Ids) -> None:
    for title in ("First", "Second", "Part"):
        await run(session, SetAside(item_id=ids[title]))


async def _all_done(session: AsyncSession, ids: Ids) -> None:
    for title in ("First", "Second", "Deep", "Part"):
        await run(session, Complete(item_id=ids[title]))


async def _all_dropped(session: AsyncSession, ids: Ids) -> None:
    for title in ("First", "Second", "Part"):
        await run(session, Drop(item_id=ids[title]))


async def _done_itself(session: AsyncSession, ids: Ids) -> None:
    await run(session, Complete(item_id=ids["Project"], drop_open=True))


CASES: list[tuple[Arrange, tuple[str, list[str]] | None]] = [
    (_nothing, ("step", ["First"])),
    (_later_priority, ("step", ["Urgent"])),
    (_planned_first, ("step", ["Second"])),
    (_first_waits, ("step", ["Second"])),
    (_first_blocked, ("step", ["Second"])),
    (_blocker_done, ("step", ["First"])),
    (_project_after_its_own, ("step", ["First"])),
    (_part_held, ("blocked", ["Second"])),
    (_all_wait, ("waiting", ["Marta", "Paul"])),
    (_all_after, ("blocked", ["Get the permit"])),
    (_all_aside, ("set_aside", [])),
    (_all_done, ("none", [])),
    (_all_dropped, None),
    (_done_itself, None),
]


@pytest.fixture
async def ids(database: Database, user_id: UUID) -> Ids:
    async with database.transaction(user_id=user_id) as session:
        found: Ids = {"work": await space(session, "Work")}
        found["Project"] = (await item(session, "Project", preset=Preset.PROJECT, space_id=found["work"])).id
        for title, parent in (("First", "Project"), ("Second", "Project"), ("Part", "Project"), ("Deep", "Part")):
            found[title] = (await item(session, title, parent_id=found[parent])).id
    return found


@pytest.mark.parametrize("case", CASES, ids=[each.__name__.strip("_") for each, _ in CASES])
async def test_the_next_step_of_a_project(
    api: AsyncClient, database: Database, user_id: UUID, ids: Ids, case: tuple[Arrange, tuple[str, list[str]] | None]
) -> None:
    arrange, expected = case
    async with database.transaction(user_id=user_id) as session:
        await arrange(session, ids)

    page = (await api.get(f"/api/items/{ids['Project']}")).json()["next_step"]
    listed = (await api.get("/api/items", params={"limit": 200})).json()["items"]
    in_list = {each["id"]: each["next_step"] for each in listed}

    assert in_list[str(ids["Project"])] == page
    if expected is None:
        assert page is None
        return
    names = [page["step"]["title"]] if page["step"] else []
    names += [each["who"] for each in page["waiting_on"]] + [each["title"] for each in page["blocked_by"]]
    assert (page["state"], names) == expected


async def test_a_run_that_reads_a_project_has_read_its_step_and_whom_it_waits_on(
    database: Database, user_id: UUID, ids: Ids
) -> None:
    async with database.transaction(user_id=user_id) as session:
        for title in ("First", "Second"):
            await run(session, Drop(item_id=ids[title]))
        with_step = loaded_in(await read_item(session, ids["Project"]))
        await wait(session, ids["Deep"], "Marta")
        waiting = loaded_in(await read_item(session, ids["Project"]))

    assert ids["Deep"] in with_step.items
    assert ids["Deep"] in waiting.whole
