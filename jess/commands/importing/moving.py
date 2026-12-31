"""
What an import does next (tech §4.8, D177): one run at a time, and at most three cards that wait for you.

`advance` looks at the rows and moves on what can: after each answer and each run, and every minute from the worker's
loop, so a run cut with its process, a failure whose time came or a limit that is over is taken up at its part. Whoever
moves one holds its chat's row, then the import's.
"""

from datetime import timedelta
from typing import Literal
from uuid import UUID

from sqlalchemy import false, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.importing import in_chat
from jess.commands.importing.becoming import GONE_THROUGH
from jess.commands.imports.views import get_import
from jess.commands.layer import Actor, execute
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.policy import BACKOFF
from jess.commands.sources.queueing import Failure
from jess.db.import_models import ImportRow
from jess.db.import_part_models import ImportPart
from jess.db.time_models import Run
from jess.jobs import defer, job

CARD, MATTER = "imports.part", "import_part:"
MOST_CARDS = 3
AT_WORK = ("grouping", "parts")
# These cost something each time: after so many, it waits for you
_COSTLY, _MOST_TRIES = (
    frozenset(
        {"answer_cut", "cut", "invalid_output", "request_refused", "too_many_steps", "unexpected", "unreadable_answer"}
    ),
    5,
)
CUT = Failure("cut", "I was cut off before the end")


async def held(session: AsyncSession, import_id: UUID) -> ImportRow:
    await in_chat.hold(session, import_id)
    return await get_import(session, import_id, lock=True)


async def parts_of(session: AsyncSession, import_id: UUID) -> list[ImportPart]:
    query = select(ImportPart).where(ImportPart.import_id == import_id).order_by(ImportPart.position)
    return list((await session.execute(query.execution_options(populate_existing=True))).scalars())


@job(name="imports.go_on")
async def go_on(session: AsyncSession, import_id: str) -> None:
    await advance(session, UUID(import_id))


async def queue_next(session: AsyncSession, import_id: UUID) -> None:
    await defer(session, go_on, import_id=str(import_id))


async def look_after(session: AsyncSession) -> None:
    """In the worker's loop."""
    from jess.commands.importing.making import imports_with_work  # noqa: PLC0415 - as below

    query = select(ImportRow.id).where(ImportRow.going.in_(AT_WORK)).order_by(ImportRow.id)
    going = (await session.execute(query)).scalars().all()
    for each in dict.fromkeys([*going, *await imports_with_work(session)]):
        await advance(session, each)
    from jess.commands.from_apps.moving import being_read, go_on_reading  # noqa: PLC0415 - it uses the imports

    for each in await being_read(session):
        await go_on_reading(session, each)


async def advance(session: AsyncSession, import_id: UUID) -> None:
    """The parts, then what you kept of them that is still to be written: that goes on once all of them are answered."""
    from jess.commands.importing.made import after_making  # noqa: PLC0415 - both move the import on
    from jess.commands.importing.making import make_next  # noqa: PLC0415

    await _next_part(session, await held(session, import_id))
    row = await held(session, import_id)
    await make_next(session, row)
    await after_making(session, row)


async def _next_part(session: AsyncSession, row: ImportRow) -> None:
    if row.going not in {*AT_WORK, "done"}:
        return
    if row.going == "grouping":
        await _group(session, row)
        return
    parts = await parts_of(session, row.id)
    waiting = sum(each.state == "asked" and each.answer is None for each in parts)
    for each in parts:
        if each.state == "prepared" and waiting < MOST_CARDS:
            await _ask(session, each.id)
            waiting += 1
            each.state = "asked"
    ahead = waiting + sum(each.state == "prepared" for each in parts)
    ours = [each for each in parts if each.kind in GONE_THROUGH]
    preparing = next((each for each in ours if each.state == "preparing"), None)
    if preparing is not None:
        await _look_at(session, row, preparing, len(ours))
        return
    following = next((each for each in ours if each.state == "waiting"), None)
    if following is None:
        if not ahead:
            await _end(session, row)
        elif row.going == "done":
            # You took an answer back
            await note(session, row.id, going="parts")
        return
    if ahead < MOST_CARDS and await is_time(session, following.next_try_at):
        await _prepare(session, row, following, len(ours))


async def _ask(session: AsyncSession, part_id: UUID) -> None:
    from jess.commands.importing.proposing import AskPart  # noqa: PLC0415 - it moves the import on

    await execute(session, AskPart(part_id=part_id), actor=Actor.JESS)


async def _end(session: AsyncSession, row: ImportRow) -> None:
    from jess.commands.importing.cleanup import offer  # noqa: PLC0415 - as above

    if row.going != "done":
        await note(session, row.id, going="done")
    await offer(session, row)


async def _group(session: AsyncSession, row: ImportRow) -> None:
    from jess.commands.importing.group_run import group_dump  # noqa: PLC0415 - as above
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415 - it uses the commands
    from jess.tools.grants import grants_for  # noqa: PLC0415 - tools use the commands

    if row.go_run_id is not None:
        state = await state_of(session, row.go_run_id)
        if state == "at_work":
            return
        await in_chat.end(session, row.go_run_id)
        if state == "stopped":
            await note(session, row.id, going="paused", go_run_id=None)
            return
        if not await cant_group(session, row.id, CUT):
            return
    elif not await is_time(session, row.next_try_at):
        return
    # Tainted, with nothing but the two tools that read the dump
    new = NewRun(
        RunKind.AGENT, "background", grants_for(RunKind.AGENT, "import"), works_for_id=row.chat_id, tainted=True
    )
    run_id = await queue_run(session, group_dump, new)
    await note(session, row.id, go_run_id=run_id)
    await in_chat.begin(session, row, run_id, "Looking at what is there")


async def _look_at(session: AsyncSession, row: ImportRow, part: ImportPart, of: int) -> None:
    assert part.run_id is not None  # noqa: S101 - a constraint
    state = await state_of(session, part.run_id)
    if state == "at_work":
        return
    await in_chat.end(session, part.run_id)
    if state == "stopped":
        await _part(session, part.id, state="waiting", run_id=None)
        await note(session, row.id, going="paused")
        return
    if await cant_prepare(session, part, CUT):
        await _prepare(session, row, part, of)


async def _prepare(session: AsyncSession, row: ImportRow, part: ImportPart, of: int) -> None:
    from jess.commands.importing.part_run import go_through_part  # noqa: PLC0415 - as above
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415 - as above

    # The reader (tech §1.3): no tools, and someone else's words from the start
    new = NewRun(RunKind.MODEL, "background", works_for_id=row.chat_id, tainted=True)
    run_id = await queue_run(session, go_through_part, new)
    await _part(session, part.id, state="preparing", run_id=run_id)
    await in_chat.begin(session, row, run_id, f"Part {part.position + 1} of {of}")


async def state_of(session: AsyncSession, run_id: UUID) -> Literal["at_work", "stopped", "lost"]:
    gone = func.coalesce(Run.lease_expires_at <= func.clock_timestamp(), false())
    status, cut = (await session.execute(select(Run.status, gone).where(Run.id == run_id))).one()
    # With its process, its lease runs out: it can write nothing after it
    return "at_work" if status == "running" and not cut else "stopped" if status == "stopped" else "lost"


async def is_time(session: AsyncSession, at: object) -> bool:
    return at is None or at <= await database_now(session)  # pyright: ignore[reportOperatorIssue] - a time


async def cant_group(session: AsyncSession, import_id: UUID, failure: Failure) -> bool:
    """Note it, for its next try. False: it waits for you now, as each try costs something, or none would help."""
    row = await get_import(session, import_id, lock=True)
    ends = gives_up(failure, row.go_tries)
    values = {"stuck": failure.code, "stuck_why": failure.why, "go_tries": row.go_tries + 1, "go_run_id": None}
    await note(session, import_id, **values, next_try_at=await next_time(session, row.go_tries))
    if ends:
        await note(session, import_id, going="paused")
    return not ends


async def cant_prepare(session: AsyncSession, part: ImportPart, failure: Failure) -> bool:
    ends = gives_up(failure, part.tries)
    values = {"state": "waiting", "run_id": None, "failure": failure.code, "why": failure.why, "tries": part.tries + 1}
    await _part(session, part.id, **values, next_try_at=await next_time(session, part.tries))
    if ends:
        await note(session, part.import_id, going="paused")
    return not ends


def gives_up(failure: Failure, tries: int) -> bool:
    return not failure.again or (failure.code in _COSTLY and tries + 1 >= _MOST_TRIES)


async def next_time(session: AsyncSession, tries: int) -> object:
    wait: timedelta = BACKOFF[min(tries, len(BACKOFF) - 1)]
    return await database_now(session) + wait


async def note(session: AsyncSession, import_id: UUID, **values: object) -> None:
    await session.execute(update(ImportRow).where(ImportRow.id == import_id).values(**values))


async def _part(session: AsyncSession, part_id: UUID, **values: object) -> None:
    await session.execute(update(ImportPart).where(ImportPart.id == part_id).values(**values))
