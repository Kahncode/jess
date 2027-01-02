"""
Reading a measure by its script (features §3), by the path that watches a page or a service (`jess.commands.watching`).

A look is a run of its own, with no tool: it reads the page or asks the service, and the script gives the number, in the
sandbox, with the text alone. The first look writes the script, and a text that is no longer the same has it mended, once.
A look that reads nothing leaves the last value, and says why. All it can write is a reading of its own measure.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, exists, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.watch_state import WatchState, plain_line
from jess.commands.goals.common import Method, made_for
from jess.commands.goals.readings import KeepRead
from jess.commands.items.common import OPEN_STATUSES
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.series import clock
from jess.commands.watching.commands import FAILS
from jess.commands.watching.looking import ask_script
from jess.commands.watching.reading import Target, UnreadError, read_now
from jess.commands.watching.running import CantTellError
from jess.commands.watching.writing import Asked, write_watch
from jess.db.goal_models import Measure, MeasureLook, MeasureReading
from jess.db.item_models import Item
from jess.db.time_models import Run
from jess.db.user import require_user
from jess.library.watching import Look, Seen
from jess.sandbox.running import NoSandboxError

MOST_AT_ONCE = 3
_COMMANDS = frozenset({KeepRead.command})
_WHY = 200


async def start_looks(session: AsyncSession) -> None:
    """The worker's pass: a look at each measure that is due. None once its goal ended, or while Jess is paused on it."""
    now = clock.now()
    query = (
        select(Measure, MeasureLook)
        .join(Item, Item.id == Measure.item_id)
        .outerjoin(MeasureLook, MeasureLook.measure_id == Measure.id)
        .where(Measure.method == Method.SCRIPT, Item.status.in_(OPEN_STATUSES), Item.jess_paused.is_(False))
        .where(~exists().where(Run.id == MeasureLook.run_id, Run.status == "running"))
        .order_by(MeasureLook.next_at.asc().nulls_first(), Measure.id)
    )
    rows = (await session.execute(query.execution_options(populate_existing=True))).all()
    for measure, look in [(measure, look) for measure, look in rows if _is_due(measure, look, now)][:MOST_AT_ONCE]:
        about, made = measure.id, made_for(measure)
        if look is not None and look.made_for != made:
            await session.execute(delete(MeasureLook).where(MeasureLook.measure_id == about))
        new = NewRun(RunKind.MODEL, "background", item_id=measure.item_id, tainted=True)
        run_id = await queue_run(session, look_at_measure, new)
        fresh = {"measure_id": about, "user_id": await require_user(session), "made_for": made}
        next_at = now + timedelta(minutes=measure.every_min or 0)
        values = {"state": WatchState(sees="").model_dump_json(), "run_id": run_id, "next_at": next_at}
        starting = insert(MeasureLook).values(**fresh, **values)
        again = {"run_id": run_id, "next_at": next_at}
        await session.execute(starting.on_conflict_do_update(index_elements=["measure_id"], set_=again))


def _is_due(measure: Measure, look: MeasureLook | None, now: datetime) -> bool:
    if look is None or look.made_for != made_for(measure):
        # As after an undo: what it knew is of another page or service, and so is when it would look again
        return True
    return look.next_at is not None and look.next_at <= now


@dataclass(frozen=True)
class _At:
    measure: Measure
    look: MeasureLook
    state: WatchState
    item: Item

    @property
    def asked(self) -> Asked:
        measure = self.measure
        says = f"{measure.name}, in {measure.unit}" if measure.unit else measure.name
        target = Target(measure.page, measure.tool_id, measure.arguments)
        lands = self.state.lands
        return Asked(says, target, self.item.space_id, self.look.script, self.look.why or "", lands, of_number=True)


@dataclass(frozen=True)
class _Found:
    script: str
    seen: Seen
    lands: str | None


@agent_job(name="measures.look")
async def look_at_measure(held: HeldRun) -> Outcome:
    from jess.ai.failures import ModelCallError  # noqa: PLC0415 - `jess.ai` uses the commands
    from jess.outside.reader import UncheckedError  # noqa: PLC0415 - as above

    async with held.record.transaction() as session:
        at = await _of_run(session, held)
    if at is None:
        return Outcome(result=RunResult.SILENT, output="Nothing is left to read")
    try:
        found = await _found(held, at)
    except (ModelCallError, UncheckedError, UnreadError, NoSandboxError) as error:
        # It passes: the next look reads it, or writes what reads it
        return await _unread(held, at, at.state.fails(clock.now()), str(error))
    except CantTellError as error:
        return await _unread(held, at, at.state.fails(clock.now()), str(error))
    except CommandError as error:
        # Nothing there says it, or no script could be written for it
        state = at.state.fails(clock.now()).model_copy(update={"mended": True})
        return await _unread(held, at, state, str(error), stops=at.look.script is None)
    return await _keep(held, at, found)


async def _of_run(session: AsyncSession, held: HeldRun) -> _At | None:
    query = select(Measure, MeasureLook, Item).join(MeasureLook, MeasureLook.measure_id == Measure.id)
    query = query.join(Item, Item.id == Measure.item_id).where(MeasureLook.run_id == held.id)
    row = (await session.execute(query)).one_or_none()
    return None if row is None else _At(row[0], row[1], WatchState.model_validate_json(row[1].state), row[2])


async def _found(held: HeldRun, at: _At) -> _Found:
    script, state = at.look.script, at.state
    if script is not None:
        read = await read_now(held, at.asked.target, state.lands)
        try:
            return _with_number(
                script, await ask_script(held, script, Look(text=read.text, kept=state.keep)), read.lands
            )
        except CantTellError:
            if state.failures + 1 < FAILS or state.mended:
                raise
    written = await write_watch(held, at.asked)
    return _with_number(written.script, written.seen, written.read.lands)


def _with_number(script: str, seen: Seen, lands: str | None) -> _Found:
    if seen.number is None:
        msg = "Its script found no number"
        raise CantTellError(msg)
    return _Found(script, seen, lands)


async def _keep(held: HeldRun, at: _At, found: _Found) -> Outcome:
    value, now = round(Decimal(str(found.seen.number)), 6), clock.now()
    state = WatchState(sees=found.seen.sees, keep=found.seen.keep, lands=found.lands)
    async with held.work(_COMMANDS).transaction() as session:
        if not await _save(session, held, at, state=state, script=found.script, read_at=now, why=None):
            return Outcome(result=RunResult.SILENT, output="It is measured otherwise now")
        last = select(MeasureReading.value).where(MeasureReading.measure_id == at.measure.id)
        last = last.order_by(MeasureReading.read_at.desc(), MeasureReading.id.desc()).limit(1)
        if await session.scalar(last) == value:
            return Outcome(result=RunResult.SILENT, output="The same number as before")
        done = await execute(session, KeepRead(measure_id=at.measure.id, value=value), actor=Actor.JESS)
    return Outcome(result=RunResult.PROGRESS, output=done.summary or "")


async def _unread(held: HeldRun, at: _At, state: WatchState, error: str, *, stops: bool = False) -> Outcome:
    """The last value stays, with its age. No failure of the run: it did look."""
    why = plain_line(error).partition(". ")[0].rstrip(".")[:_WHY]
    more = {"next_at": None} if stops else {}
    async with held.work().transaction() as session:
        await _save(session, held, at, state=state, why=why, **more)
    return Outcome(result=RunResult.SILENT, output=f"I can't read {at.measure.name}: {why}")


async def _save(session: AsyncSession, held: HeldRun, at: _At, *, state: WatchState, **values: Any) -> bool:  # noqa: ANN401 - columns
    """False: it was set otherwise meanwhile, so what this look read is of another number."""
    query = select(Measure).where(Measure.id == at.measure.id).with_for_update()
    now = (await session.scalars(query.execution_options(populate_existing=True))).one_or_none()
    if now is None or made_for(now) != at.look.made_for:
        return False
    mine = (MeasureLook.measure_id == at.measure.id) & (MeasureLook.run_id == held.id)
    saving = update(MeasureLook).where(mine).values(state=state.model_dump_json(), **values)
    return (await session.execute(saving.returning(MeasureLook.measure_id))).one_or_none() is not None
