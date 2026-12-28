"""What you never get to: found only where it is on, once nothing happened to it for 4 weeks, unless left alone."""

from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import psycopg
import pytest
from httpx2 import AsyncClient
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor, execute, undo
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import Owner, Preset, Priority
from jess.commands.items.lifecycle import Complete
from jess.commands.items.links import Link, LinkKind
from jess.commands.items.log import EntryKind, write_to_log
from jess.commands.items.waiting import SetAside, SetWaiting
from jess.commands.layer import ChangeSetRow, recording
from jess.commands.mail_follow_ups.answers import EndWait
from jess.commands.objectives.commands import ChooseForWeek
from jess.commands.slow_burn.commands import BringUpAgain, LeaveAlone, PassOver, TurnSlowBurn
from jess.commands.slow_burn.finding import NeverGotTo, never_got_to
from jess.db.database import Database
from jess.db.item_models import WaitingOn
from jess.db.planning_models import PlannedBlock
from jess.db.user import require_user
from tests.conftest import write_headers
from tests.databases import ScratchDatabase
from tests.items import item, run, space

type Ids = dict[str, UUID]
type Arrange = Callable[[AsyncSession, Ids], Awaitable[Any]]

AGES = {
    "items": ("created_at", "done_at"),
    "change_sets": ("created_at",),
    "item_events": ("created_at",),
}


def days_pass(database: ScratchDatabase, days: int) -> None:
    """All that happened so far is that much older. As a superuser, with no trigger acting on it."""
    url = database.admin_url.set(drivername="postgresql").render_as_string(hide_password=False)
    with psycopg.connect(url) as connection:
        connection.execute("SET LOCAL session_replication_role = replica")
        for table, columns in AGES.items():
            older = ", ".join(f"{column} = {column} - make_interval(days => {days})" for column in columns)
            connection.execute(f"UPDATE {table} SET {older}".encode())  # noqa: S608 - the names above


@pytest.fixture
async def ids(database: Database, user_id: UUID, migrated_database: ScratchDatabase) -> Ids:
    """For five weeks, nothing happened to a task and a project of your own life, and a task at work."""
    async with database.transaction(user_id=user_id) as session:
        found: Ids = {"personal": await space(session, "Personal"), "work": await space(session, "Work")}
        found["Gate"] = (await item(session, "Gate", space_id=found["personal"])).id
        found["Attic"] = (await item(session, "Attic", preset=Preset.PROJECT, space_id=found["personal"])).id
        for title in ("Sort boxes", "Sell the bed"):
            found[title] = (await item(session, title, parent_id=found["Attic"])).id
        found["Archive"] = (await item(session, "Archive", space_id=found["work"])).id
    days_pass(migrated_database, 35)
    return found


def titles(found: list[NeverGotTo]) -> list[str]:
    return [each.item.title for each in found]


async def test_it_is_found_where_it_is_on_with_since_when_and_its_step(
    api: AsyncClient, database: Database, user_id: UUID, ids: Ids
) -> None:
    gate, attic = (await api.get("/api/slow-burn")).json()

    assert (gate["item"]["title"], gate["last"], gate["was_planned"], gate["step"]) == ("Gate", "added", False, None)
    assert (attic["item"]["title"], attic["step"]["title"]) == ("Attic", "Sort boxes")
    since = datetime.now(UTC) - datetime.fromisoformat(gate["since"])
    assert timedelta(days=35) <= since < timedelta(days=36)

    turned = await api.put(f"/api/slow-burn/spaces/{ids['work']}", json={"on": True}, headers=write_headers())
    assert turned.status_code == 200, turned.text
    spaces = (await api.get("/api/slow-burn/spaces")).json()
    assert [(each["name"], each["on"]) for each in spaces] == [("Personal", True), ("Work", True)]
    async with database.transaction(user_id=user_id) as session:
        assert set(titles(await never_got_to(session))) == {"Gate", "Attic", "Archive"}
        await run(session, TurnSlowBurn(space_id=ids["personal"], on=False))
        assert titles(await never_got_to(session)) == ["Archive"]


def change(title: str, **fields: Any) -> Arrange:  # noqa: ANN401
    async def arrange(session: AsyncSession, ids: Ids) -> None:
        await run(session, ChangeItem(item_id=ids[title], **fields))

    return arrange


def plan(title: str, days: int) -> Arrange:
    async def arrange(session: AsyncSession, ids: Ids) -> None:
        starts_at = datetime.now(UTC) + timedelta(days=days)
        values = {"id": uuid7(), "user_id": await require_user(session), "item_id": ids[title], "kind": "work"}
        values |= {"starts_at": starts_at, "ends_at": starts_at + timedelta(hours=1)}
        async with recording(session, ChangeSetRow(actor=Actor.JESS, summary="Planned")):
            await session.execute(insert(PlannedBlock).values(**values))

    return arrange


async def _choose_attic(session: AsyncSession, ids: Ids) -> None:
    today = datetime.now(UTC).date()
    await run(session, ChooseForWeek(item_ids=(ids["Attic"],), week=today - timedelta(days=today.weekday())))


async def _note(session: AsyncSession, ids: Ids) -> None:
    await write_to_log(session, ids["Gate"], EntryKind.NOTE, "The hinge is rusty", actor=Actor.YOU)


async def _wait(session: AsyncSession, ids: Ids) -> None:
    wait = SetWaiting(item_id=ids["Gate"], who="The smith", what="A hinge", chase_on=date(2027, 1, 8))
    await execute(session, wait, actor=Actor.JESS)


async def _wait_changed_then_over(session: AsyncSession, ids: Ids) -> None:
    """Only the change of the wait is yours."""
    await _wait(session, ids)
    await run(session, SetWaiting(item_id=ids["Gate"], who="The smith", what="A hinge", chase_on=date(2027, 1, 15)))
    wait_id = (await session.execute(select(WaitingOn.id).where(WaitingOn.item_id == ids["Gate"]))).scalar_one()
    await execute(session, EndWait(wait_id=wait_id), actor=Actor.JESS)


async def _block(session: AsyncSession, ids: Ids) -> None:
    await run(session, Link(kind=LinkKind.BLOCKS, from_item_id=ids["Archive"], to_item_id=ids["Gate"]))


async def _aside(session: AsyncSession, ids: Ids) -> None:
    await execute(session, SetAside(item_id=ids["Gate"]), actor=Actor.JESS)


async def _finish_a_step(session: AsyncSession, ids: Ids) -> None:
    await run(session, Complete(item_id=ids["Sort boxes"]))


async def _pass_over(session: AsyncSession, ids: Ids) -> None:
    await run(session, PassOver(item_id=ids["Gate"]))


async def _changed_by_jess(session: AsyncSession, ids: Ids) -> None:
    await execute(session, ChangeItem(item_id=ids["Gate"], estimate_min=30), actor=Actor.JESS)


BOTH = {"Gate", "Attic"}
CASES: dict[str, tuple[Arrange, set[str]]] = {
    "edited": (change("Gate", priority=Priority.LOW), {"Attic"}),
    "changed by Jess": (_changed_by_jess, BOTH),
    "passed over": (_pass_over, BOTH),
    "noted": (_note, {"Attic"}),
    "planned to come": (plan("Gate", 3), {"Attic"}),
    "planned 3 weeks ago": (plan("Gate", -21), {"Attic"}),
    "planned 5 weeks ago": (plan("Gate", -35), BOTH),
    "waiting": (_wait, {"Attic"}),
    "its wait changed, then over": (_wait_changed_then_over, {"Attic"}),
    "blocked": (_block, {"Attic"}),
    "set aside": (_aside, {"Attic"}),
    # What happened in it happened to it: what is left of it is found by itself
    "a step done": (_finish_a_step, {"Gate", "Sell the bed"}),
    "the project chosen": (_choose_attic, {"Gate"}),
}


@pytest.mark.parametrize("name", CASES)
async def test_what_happened_lately_is_not_found(database: Database, user_id: UUID, ids: Ids, name: str) -> None:
    arrange, expected = CASES[name]
    async with database.transaction(user_id=user_id) as session:
        await arrange(session, ids)
    async with database.transaction(user_id=user_id) as session:
        assert set(titles(await never_got_to(session))) == expected


async def test_left_alone_it_is_never_found_until_you_take_that_back(
    api: AsyncClient, database: Database, user_id: UUID, ids: Ids
) -> None:
    async with database.transaction(user_id=user_id) as session:
        for title in ("Gate", "Gate", "Attic"):
            await run(session, PassOver(item_id=ids[title]))
        assert [each.passed_over for each in await never_got_to(session)] == [2, 1]
        # A step left alone is never the one brought up for its project
        await run(session, LeaveAlone(item_id=ids["Sort boxes"]))
        steps = {each.item.title: each.step and each.step.title for each in await never_got_to(session)}
        assert steps == {"Gate": None, "Attic": "Sell the bed"}

    for title in ("Gate", "Attic"):
        left = await api.post(f"/api/items/{ids[title]}/leave-alone", headers=write_headers())
        assert left.status_code == 200, left.text
    assert (await api.get("/api/slow-burn")).json() == []
    assert (await api.get(f"/api/items/{ids['Gate']}")).json()["left_alone"] is True

    async with database.transaction(user_id=user_id) as session:
        await undo(session, UUID(left.json()["change_set_id"]), actor=Actor.YOU)
        await run(session, BringUpAgain(item_id=ids["Gate"]))
        found = {each.item.title: each.passed_over for each in await never_got_to(session)}
    assert found == {"Gate": 0, "Attic": 1}


async def test_the_best_candidate_comes_first(
    database: Database, user_id: UUID, migrated_database: ScratchDatabase
) -> None:
    today = datetime.now(UTC).date()
    async with database.transaction(user_id=user_id) as session:
        home = await space(session, "Personal")
        await item(session, "Oldest", space_id=home)
    days_pass(migrated_database, 60)
    async with database.transaction(user_id=user_id) as session:
        await item(session, "Plain", space_id=home)
        await item(session, "Due far, short", space_id=home, due=today + timedelta(days=200), estimate_min=60)
        await item(session, "Due far, long", space_id=home, due=today + timedelta(days=200), estimate_min=60 * 60)
        await item(session, "High", space_id=home, priority=Priority.HIGH)
        await item(session, "Jess's", space_id=home, owner=Owner.JESS)
    days_pass(migrated_database, 30)
    async with database.transaction(user_id=user_id) as session:
        found = await never_got_to(session)

    assert titles(found) == ["Due far, long", "Oldest", "High", "Plain", "Due far, short"]
    assert found[0].start_by == today + timedelta(days=200) - timedelta(weeks=30)
