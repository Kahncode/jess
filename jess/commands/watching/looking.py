"""
One look of a watch (tech §3.3): read what it watches, ask its script, and fire it when it happened.

- The script tells when code can. When only a reader can, a small model reads what it saw, and only when that changed.
- Nothing fires a look that couldn't read, or whose script doesn't know the text. After a few in a row, the script is
  mended when the text is what changed; a site that stays away for a day, or a script that can't be mended, is said once.
- At the spending limit nothing is kept, so the same change is read once there is room again.
"""

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.conditions.polling import FireCondition
from jess.commands.conditions.watch_state import WatchState, plain_line, watch_state
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.library.ran import EndedScript, record_script
from jess.commands.library.recorded import settle
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.series import clock
from jess.commands.watching.cards import broken
from jess.commands.watching.commands import FAILS, TellsAgain, save_state
from jess.commands.watching.reading import Read, Target, UnreadError, read_now
from jess.commands.watching.running import CantTellError, run_watch
from jess.commands.watching.writing import Asked, write_watch
from jess.data_repo import blob_id
from jess.db.database import data_root
from jess.db.models import Item
from jess.db.reminder_models import Condition, ConditionState
from jess.db.user import require_user
from jess.library.bench import Bench
from jess.library.tree import script_path
from jess.library.watching import Look, Seen
from jess.sandbox.running import NoSandboxError

# A site down for a night is no news
_LONG = timedelta(hours=24)
_COMMANDS = frozenset({FireCondition.command, TellsAgain.command, RaiseDecision.command})


@dataclass(frozen=True)
class _Watch:
    condition: Condition
    state: WatchState
    item: Item

    @property
    def says(self) -> str:
        return self.condition.says or ""


class WhetherItHappened(BaseModel):
    model_config = ConfigDict(extra="forbid")
    happened: bool


@agent_job(name="conditions.look")
async def look(held: HeldRun) -> Outcome:
    from jess.ai.failures import ModelCallError  # noqa: PLC0415 - `jess.ai` uses the commands

    async with held.record.transaction() as session:
        watch = await _of_run(session, held)
    if watch is None:
        return Outcome(result=RunResult.SILENT, output="Nothing is left to look for")
    try:
        read = await read_now(held, Target.of(watch.condition), watch.state.lands)
        seen = await _asked(held, watch, read)
        happened = await _happened(held, watch, read, seen)
    except UnreadError as error:
        return await _unread(held, watch, str(error))
    except CantTellError as error:
        return await _unknown(held, watch, str(error))
    except ModelCallError as error:
        return Outcome(result=RunResult.FAILED, output=f"{error}. The same change is read at the next look")
    return await _saw(held, watch, seen, happened=happened)


async def _of_run(session: AsyncSession, held: HeldRun) -> _Watch | None:
    query = (
        select(Condition, ConditionState.state, Item)
        .join(ConditionState, ConditionState.condition_id == Condition.id)
        .where(ConditionState.run_id == held.id, Condition.fired_at.is_(None), Item.id == held.item_id)
    )
    row = (await session.execute(query)).one_or_none()
    if row is None or (state := watch_state(row[1])) is None:
        return None
    return _Watch(row[0], state, row[2])


async def _asked(held: HeldRun, watch: _Watch, read: Read) -> Seen:
    """What its script says, as a run of its own in the record."""
    name = watch.condition.script or ""
    async with held.record.transaction() as session:
        code = (await settle(session)).in_use.get(script_path(name))
    if code is None:
        msg = "Its script is gone"
        raise CantTellError(msg)
    did = EndedScript(name, blob_id(code), datetime.now(UTC), RunResult.SILENT, "Looked")
    try:
        seen = await run_watch(Bench.of(held), name, code, Look(text=read.text, kept=watch.state.keep))
    except CantTellError as error:
        await record_script(held, replace(did, outcome=RunResult.FAILED, said=str(error)))
        raise
    await record_script(held, did)
    return seen


async def _happened(held: HeldRun, watch: _Watch, read: Read, seen: Seen) -> bool:
    """What code can tell needs no model; nor does what is as it was."""
    from jess.agents.prompts import prompt  # noqa: PLC0415 - the agents use the commands
    from jess.ai.client import ModelCalls  # noqa: PLC0415 - as above
    from jess.outside.reader import Material, read_outside  # noqa: PLC0415 - as above

    if seen.came_true is not None:
        return seen.came_true
    sees = plain_line(seen.sees)
    if sees == watch.state.sees:
        return False
    async with held.record.transaction() as session:
        user, name = await require_user(session), await assistant_name(session, data_root(session))
    purpose = Purpose(Role.CLASSIFIER, space_id=watch.item.space_id, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user, purpose)
    beside = f"The user waits until {watch.says}."
    material = Material(read.found_in, "What it says now", f"Before: {watch.state.sees}\nNow: {sees}")
    try:
        said = await read_outside(
            held, model, prompt("watch-changed", name), material, WhetherItHappened, beside=beside
        )
    except CommandError as error:
        from jess.ai.failures import ModelCallError  # noqa: PLC0415 - as above

        if isinstance(error, ModelCallError):
            raise
        # Held back or not checked, nobody read what changed: it stays to be read
        raise UnreadError(str(error)) from error
    return said.happened


async def _saw(held: HeldRun, watch: _Watch, seen: Seen, *, happened: bool) -> Outcome:
    condition_id = watch.condition.id
    async with held.work(_COMMANDS).transaction() as session:
        await _lock(session, watch)
        await save_state(session, condition_id, watch.state.works(seen.sees, seen.keep))
        if watch.state.told:
            await execute(session, TellsAgain(condition_id=condition_id), actor=Actor.JESS)
        if happened:
            await execute(session, FireCondition(condition_id=condition_id, by="check"), actor=Actor.JESS)
    if happened:
        return Outcome(result=RunResult.DELIVER, output=f"It happened: {watch.says}")
    return Outcome(result=RunResult.SILENT, output=f"Not yet: {watch.says}")


async def _lock(session: AsyncSession, watch: _Watch) -> None:
    await session.execute(select(Condition.id).where(Condition.id == watch.condition.id).with_for_update())


def _failed(watch: _Watch, now: datetime) -> WatchState:
    since = watch.state.failing_since or now
    return watch.state.model_copy(update={"failures": watch.state.failures + 1, "failing_since": since})


async def _unread(held: HeldRun, watch: _Watch, why: str) -> Outcome:
    """The site or the service is what fails: only time mends it."""
    state, now = _failed(watch, clock.now()), clock.now()
    assert state.failing_since is not None  # noqa: S101 - just written
    tell = state.failures >= FAILS and now - state.failing_since >= _LONG and not state.told
    return await _keep_failed(held, watch, state, why, tell=tell)


async def _unknown(held: HeldRun, watch: _Watch, why: str) -> Outcome:
    """The text is there, and isn't what the script was written for."""
    from jess.ai.failures import ModelCallError  # noqa: PLC0415 - `jess.ai` uses the commands
    from jess.outside.reader import UncheckedError  # noqa: PLC0415 - as above

    state = _failed(watch, clock.now())
    if state.failures < FAILS or state.mended:
        return await _keep_failed(held, watch, state, why, tell=False)
    condition = watch.condition
    asked = Asked(watch.says, Target.of(condition), watch.item.space_id, condition.script, why, watch.state.lands)
    try:
        written = await write_watch(held, asked)
    except (ModelCallError, UncheckedError, UnreadError, NoSandboxError) as error:
        # It passes, and nothing was tried: the next look mends it
        return await _keep_failed(held, watch, state, str(error), tell=False)
    except CommandError as error:
        failed = state.model_copy(update={"mended": True})
        return await _keep_failed(held, watch, failed, plain_line(str(error)).rstrip("."), tell=not state.told)
    # It may have happened meanwhile: seen anew, as what changed
    seen = written.seen
    return await _saw(held, watch, seen, happened=written.happened if seen.came_true is None else seen.came_true)


async def _keep_failed(held: HeldRun, watch: _Watch, state: WatchState, why: str, *, tell: bool) -> Outcome:
    async with held.work(_COMMANDS).transaction() as session:
        await _lock(session, watch)
        if tell:
            await execute(session, await broken(session, watch.condition, state, why), actor=Actor.JESS)
            state = state.model_copy(update={"told": True})
        await save_state(session, watch.condition.id, state)
    # No failure of the run: it did look, and it is tried again
    return Outcome(result=RunResult.SILENT, output=f"I can't tell whether {watch.says}: {why}")
