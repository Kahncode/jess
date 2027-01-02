"""Items' rules: no loops, a parent's space, waits, finishing, dropping and bringing back (features §3, §4)."""

from collections.abc import Callable
from datetime import date
from typing import LiteralString
from uuid import UUID

import psycopg
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor, Command, execute, undo
from jess.commands.items.change import ChangeItem
from jess.commands.items.circles import BlocksLoopError, BlocksWhatIsInItError
from jess.commands.items.common import Owner, Preset, Status
from jess.commands.items.lifecycle import BringBack, Complete, Drop, OpenItemsError
from jess.commands.items.links import Link, LinkKind
from jess.commands.items.structure import ChangeParent, MoveToSpace, ParentLoopError
from jess.commands.items.waiting import SetWaiting
from jess.commands.layer import ChangeSetRow, RuleBrokenError, recording
from jess.db.database import Database
from jess.db.models import Item, ItemEvent, WaitingOn
from tests.conftest import ScratchDatabase
from tests.items import item, run, space


async def statuses(session: AsyncSession, *ids: UUID) -> list[str]:
    rows = dict((await session.execute(select(Item.id, Item.status).where(Item.id.in_(ids)))).all())
    return [rows[i] for i in ids]


async def test_an_item_never_goes_inside_itself(database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        top = await item(session, "Top", preset=Preset.PROJECT, space_id=await space(session, "Work"))
        middle = await item(session, "Middle", parent_id=top.id)
        bottom = await item(session, "Bottom", parent_id=middle.id)
        for parent in (top, bottom):
            with pytest.raises(ParentLoopError):
                await run(session, ChangeParent(item_id=top.id, parent_id=parent.id))
        a, b = await item(session, "A", parent_id=top.id), await item(session, "B", parent_id=top.id)
        await run(session, Link(kind=LinkKind.BLOCKS, from_item_id=a.id, to_item_id=b.id))
        await run(session, Link(kind=LinkKind.BLOCKS, from_item_id=b.id, to_item_id=bottom.id))
        with pytest.raises(BlocksLoopError) as refused:
            await run(session, Link(kind=LinkKind.BLOCKS, from_item_id=bottom.id, to_item_id=a.id))
        assert [each.title for each in refused.value.chain] == ["Bottom", "B", "A"]
        with pytest.raises(BlocksWhatIsInItError):
            await run(session, Link(kind=LinkKind.BLOCKS, from_item_id=top.id, to_item_id=bottom.id))


def _parent(a: UUID, b: UUID) -> Command:
    return ChangeParent(item_id=a, parent_id=b)


def _blocks(a: UUID, b: UUID) -> Command:
    return Link(kind=LinkKind.BLOCKS, from_item_id=a, to_item_id=b)


@pytest.mark.parametrize("make", [_parent, _blocks])
async def test_two_requests_cannot_make_a_loop_together(
    database: Database, user_id: UUID, make: Callable[[UUID, UUID], Command]
) -> None:
    async with database.transaction(user_id=user_id) as session:
        work = await space(session, "Work")
        a, b = (await item(session, "A", space_id=work)).id, (await item(session, "B", space_id=work)).id

    async def second(lock_timeout: str = "0") -> None:
        async with database.transaction(user_id=user_id) as session:
            await session.execute(text(f"SET LOCAL lock_timeout = '{lock_timeout}'"))
            await execute(session, make(b, a), actor=Actor.YOU)

    async with database.transaction(user_id=user_id) as first:
        await execute(first, make(a, b), actor=Actor.YOU)
        # While the first one is not committed, the second can't check for a loop: it waits, here no longer than 10 ms
        with pytest.raises(OperationalError) as waited:
            await second("10ms")
        assert isinstance(waited.value.orig, psycopg.errors.LockNotAvailable)
    with pytest.raises((ParentLoopError, BlocksLoopError)):
        await second()


async def test_writing_an_item_under_a_parent_leaves_the_tree_lock_free(database: Database, user_id: UUID) -> None:
    # Regression: the loop check took the tree lock after the command's row locks on every write of an item under a
    # parent, so it deadlocked with a ChangeParent holding the tree lock and waiting for those rows
    async with database.transaction(user_id=user_id) as session:
        project = await item(session, "Offsite", preset=Preset.PROJECT, space_id=await space(session, "Work"))
        task = await item(session, "Book the room", parent_id=project.id)

    async with database.transaction(user_id=user_id) as first:
        await item(first, "Order lunch", parent_id=project.id)
        await run(first, SetWaiting(item_id=task.id, who="The venue", what="A quote", chase_on=date(2027, 1, 8)))
        async with database.transaction(user_id=user_id) as second:
            await second.execute(text("SET LOCAL lock_timeout = '0'"))
            await second.execute(text("SELECT jess_lock_item_tree()"))


async def test_an_undo_that_would_make_a_loop_is_refused(database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        outer = await item(session, "Outer", space_id=await space(session, "Work"))
        inner = await item(session, "Inner", parent_id=outer.id)
        moved_out = await execute(session, ChangeParent(item_id=inner.id, parent_id=None), actor=Actor.YOU)
        await run(session, ChangeParent(item_id=outer.id, parent_id=inner.id))

        assert moved_out.change_set_id is not None
        with pytest.raises(RuleBrokenError) as refused:
            await undo(session, moved_out.change_set_id, actor=Actor.YOU)
        assert refused.value.rule == "parent_loop"


async def test_an_item_always_has_its_parents_space(database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        work, home = await space(session, "Work"), await space(session, "Home")
        project = await item(session, "Move house", preset=Preset.PROJECT, space_id=work)
        task = await item(session, "Pack", parent_id=project.id)
        step = await item(session, "Buy boxes", parent_id=task.id)
        stray = await item(session, "Call the movers", space_id=work)

        moved = await execute(session, MoveToSpace(item_id=project.id, space_id=home), actor=Actor.YOU)
        await run(session, ChangeParent(item_id=stray.id, parent_id=project.id))
        rows = await session.execute(select(Item.space_id).where(Item.id.in_([project.id, task.id, step.id, stray.id])))
        assert set(rows.scalars()) == {home}

        # Undoing the move would leave the stray task, moved in since, in another space than its project's
        assert moved.change_set_id is not None
        with pytest.raises(RuleBrokenError) as refused:
            await undo(session, moved.change_set_id, actor=Actor.YOU)
        assert refused.value.rule == "parent_space"


async def test_moving_a_task_out_of_its_project_to_another_space_undoes_in_one_step(
    database: Database, user_id: UUID
) -> None:
    async with database.transaction(user_id=user_id) as session:
        work, home = await space(session, "Work"), await space(session, "Home")
        project = await item(session, "Move house", preset=Preset.PROJECT, space_id=work)
        task = await item(session, "Pack", parent_id=project.id)

        moved = await execute(session, MoveToSpace(item_id=task.id, space_id=home), actor=Actor.YOU)
        assert (moved.value.parent_id, moved.value.space_id) == (None, home)

        assert moved.change_set_id is not None
        await undo(session, moved.change_set_id, actor=Actor.YOU)
        row = (await session.execute(select(Item.parent_id, Item.space_id).where(Item.id == task.id))).one()
        assert tuple(row) == (project.id, work)


# Writes a command could make that break the rules the database keeps, and the rule each breaks
BROKEN: list[tuple[LiteralString, str]] = [
    ("UPDATE items SET space_id = :other WHERE id = :child", "parent_space"),
    ("UPDATE items SET status = 'waiting' WHERE id = :child", "wait"),
    (
        (
            "INSERT INTO waiting_on (id, user_id, item_id, who, what, chase_on)"
            " VALUES (uuidv7(), jess_user_id(), :child, 'Anna', 'An answer', '2027-01-04')"
        ),
        "wait",
    ),
]


@pytest.mark.parametrize(("statement", "rule"), BROKEN)
async def test_the_database_refuses_a_command_that_breaks_a_rule(
    database: Database, user_id: UUID, statement: LiteralString, rule: str
) -> None:
    async with database.transaction(user_id=user_id) as session:
        work, other = await space(session, "Work"), await space(session, "Home")
        child = await item(session, "Child", parent_id=(await item(session, "Parent", space_id=work)).id)
        with pytest.raises(RuleBrokenError) as refused:
            async with recording(session, ChangeSetRow(actor=Actor.YOU, summary="Broken")):
                await session.execute(text(statement), {"child": child.id, "other": other})
        assert refused.value.rule == rule


async def test_a_wait_never_changes_the_owner_and_closes_when_the_item_stops_waiting(
    database: Database, user_id: UUID
) -> None:
    async with database.transaction(user_id=user_id) as session:
        task = await item(session, "Fix the boiler", space_id=await space(session, "Home"), owner=Owner.JESS)
        waiting = await run(
            session, SetWaiting(item_id=task.id, who="Mr. Brandt", what="Access", chase_on=date(2027, 1, 8))
        )
        resumed = await run(session, ChangeItem(item_id=task.id, status=Status.IN_PROGRESS))

        assert (waiting.status, waiting.owner, resumed.status, resumed.owner) == (
            "waiting",
            "jess",
            "in_progress",
            "jess",
        )
        open_waits = await session.execute(select(WaitingOn).where(WaitingOn.closed_at.is_(None)))
        assert open_waits.scalars().all() == []


async def test_finishing_an_item_with_open_items_under_it(database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        project = await item(session, "Workshop", preset=Preset.PROJECT, space_id=await space(session, "Work"))
        done = await item(session, "Book the room", parent_id=project.id)
        await run(session, Complete(item_id=done.id))
        tasks = [(await item(session, title, parent_id=project.id)).id for title in ("Outline", "Handouts")]
        tasks.append((await item(session, "Slides", parent_id=tasks[0])).id)

        with pytest.raises(OpenItemsError) as refused:
            await run(session, Complete(item_id=project.id))
        assert refused.value.details() == {"open": 3}
        assert await statuses(session, project.id, *tasks) == ["not_started"] * 4

        finished = await execute(session, Complete(item_id=project.id, drop_open=True), actor=Actor.YOU)
        assert await statuses(session, project.id, done.id, *tasks) == ["done", "done", *["dropped"] * 3]
        assert finished.change_set_id is not None
        await undo(session, finished.change_set_id, actor=Actor.YOU)
        assert await statuses(session, project.id, done.id, *tasks) == ["not_started", "done", *["not_started"] * 3]


async def test_a_dropped_item_comes_back_with_what_was_dropped_with_it(database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        project = await item(session, "Trip", preset=Preset.PROJECT, space_id=await space(session, "Home"))
        earlier = await item(session, "Book a hotel", parent_id=project.id)
        await run(session, Drop(item_id=earlier.id))
        started = await item(session, "Pack", parent_id=project.id)
        await run(session, ChangeItem(item_id=started.id, status=Status.IN_PROGRESS))
        waiting = await item(session, "Visa", parent_id=started.id)
        await run(session, SetWaiting(item_id=waiting.id, who="The embassy", what="A visa", chase_on=date(2027, 2, 1)))

        await run(session, Drop(item_id=project.id))
        assert await statuses(session, project.id, earlier.id, started.id, waiting.id) == ["dropped"] * 4
        await run(session, BringBack(item_id=project.id))

        assert await statuses(session, project.id, earlier.id, started.id, waiting.id) == [
            "not_started",
            "dropped",
            "in_progress",
            "waiting",
        ]
        open_wait = select(WaitingOn.who).where(WaitingOn.item_id == waiting.id, WaitingOn.closed_at.is_(None))
        assert (await session.execute(open_wait)).scalar_one() == "The embassy"


async def test_every_status_change_goes_to_the_update_log_an_undo_included(database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        task = await item(session, "Call the bank", space_id=await space(session, "Home"))
        done = await execute(session, Complete(item_id=task.id), actor=Actor.JESS)
        assert done.change_set_id is not None
        undone = await undo(session, done.change_set_id, actor=Actor.YOU)

        log = await session.execute(
            select(ItemEvent.actor, ItemEvent.change_set_id, ItemEvent.from_status, ItemEvent.to_status)
            .where(ItemEvent.item_id == task.id)
            .order_by(ItemEvent.id)
        )
        assert [tuple(row) for row in log] == [
            ("jess", done.change_set_id, "not_started", "done"),
            ("you", undone, "done", "not_started"),
        ]


APP_REFUSED: list[LiteralString] = [
    "UPDATE item_events SET text = 'Changed'",
    "DELETE FROM item_events",
    "UPDATE items SET origin_kind = 'extracted', tainted = true",
    "UPDATE items SET origin_ref = uuidv7()",
    "UPDATE items SET tainted = false",
]


@pytest.mark.parametrize("statement", APP_REFUSED)
async def test_the_app_account_cannot_rewrite_the_update_log_nor_an_items_origin(
    database: Database, user_id: UUID, migrated_database: ScratchDatabase, statement: LiteralString
) -> None:
    async with database.transaction(user_id=user_id) as session:
        task = await item(session, "Answer Anna", space_id=await space(session, "Work"))
        await run(session, Complete(item_id=task.id))
    with psycopg.connect(migrated_database.app_url.render_as_string(hide_password=False)) as app:
        app.execute("SELECT set_config('jess.user_id', %s, false)", (str(user_id),))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app.execute(statement)
