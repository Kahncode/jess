"""
The scripts and the skills you kept of an import, written one after the other in the background (tech §4.6, §4.8).

What is to be written is told by the things you kept, never by a list of its own, so an undo of your yes takes it back.
Those a routine needs come first, scripts before skills. Each is written by a run (`writing_run`) as anything from
outside is: a change that waits, checked. Your yes was to what it does, so code then uses it (`use_written`). It is
checked again there, on what is in use then.
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import timedelta
from http import HTTPStatus
from typing import Literal
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.importing import in_chat
from jess.commands.importing.becoming import BECOMES, Outcome, PartKind
from jess.commands.importing.moving import CUT, gives_up, held, is_time, next_time, note, queue_next, state_of
from jess.commands.importing.work import RoutineBecomes, ScriptBecomes, SkillBecomes, named_by
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.library.changing import ChecksFailedError
from jess.commands.library.drafts import DraftNotFoundError, remove_draft
from jess.commands.library.recorded import NotCheckedError
from jess.commands.library.using_drafts import DraftOutdatedError, use_draft
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.secrets.client import SecretsClient
from jess.commands.sources.queueing import Failure
from jess.db.import_models import ImportRow
from jess.db.import_part_models import ImportMaking, ImportPart, ImportThing
from jess.db.user import require_user
from jess.jobs import Work, defer_at, long_job
from jess.jobs.repeated import forget_ended, queued_values
from jess.library.bench import Bench
from jess.settings import get_settings

type MakingState = Literal["waiting", "writing", "written", "made", "failed"]
STATE: TypeAdapter[MakingState] = TypeAdapter(MakingState)
_USE = "imports.use_written"
_USE_AGAIN = timedelta(minutes=1)
_FRESH = {"populate_existing": True}


@dataclass(frozen=True)
class ToMake:
    thing: ImportThing
    becomes: ScriptBecomes | SkillBecomes
    # None: not begun
    making: ImportMaking | None
    import_id: UUID

    @property
    def state(self) -> str:
        return "waiting" if self.making is None else self.making.state


async def makings_of(session: AsyncSession, thing_ids: Collection[UUID]) -> dict[UUID, ImportMaking]:
    query = select(ImportMaking).where(ImportMaking.thing_id.in_(thing_ids))
    return {each.thing_id: each for each in (await session.execute(query.execution_options(**_FRESH))).scalars()}


async def kept_work(session: AsyncSession, import_id: UUID) -> list[ImportThing]:
    """What you kept of its jobs, scripts and skills."""
    query = (
        select(ImportThing)
        .join(ImportPart, ImportPart.id == ImportThing.part_id)
        .where(ImportPart.import_id == import_id, ImportPart.kind == PartKind.WORK, ImportPart.answer == "kept")
        .where(ImportThing.outcome == Outcome.PROPOSED)
        .order_by(ImportPart.position, ImportThing.position)
    )
    return list((await session.execute(query.execution_options(**_FRESH))).scalars())


async def to_make(session: AsyncSession, import_id: UUID) -> list[ToMake]:
    """In the order they are written."""
    things = [(each, BECOMES.validate_python(each.becomes)) for each in await kept_work(session, import_id)]
    makings = await makings_of(session, [each.id for each, _ in things])
    needed = {named for _, becomes in things if isinstance(becomes, RoutineBecomes) for named in named_by(becomes)}
    found = [
        ToMake(each, becomes, makings.get(each.id), import_id)
        for each, becomes in things
        if isinstance(becomes, ScriptBecomes | SkillBecomes)
    ]
    # A skill may call a script
    return sorted(found, key=lambda one: ((one.becomes.kind, one.becomes.name) not in needed, one.becomes.kind))


async def one_to_make(session: AsyncSession, thing_id: UUID) -> ToMake | None:
    """None: it isn't to be made any more, as when you took your yes back."""
    query = select(ImportPart.import_id).join(ImportThing, ImportThing.part_id == ImportPart.id)
    import_id = (await session.execute(query.where(ImportThing.id == thing_id))).scalar_one_or_none()
    if import_id is None:
        return None
    return next((each for each in await to_make(session, import_id) if each.thing.id == thing_id), None)


async def imports_with_work(session: AsyncSession) -> list[UUID]:
    """Those whose jobs, scripts or skills you kept some of, for the worker's loop."""
    query = select(ImportPart.import_id).where(ImportPart.kind == PartKind.WORK, ImportPart.answer == "kept")
    return list((await session.execute(query.distinct().order_by(ImportPart.import_id))).scalars())


async def make_next(session: AsyncSession, row: ImportRow) -> None:
    """Whoever calls it holds the import. One is written at a time. Paused, nothing starts."""
    all_of_them = await to_make(session, row.id)
    for each in all_of_them:
        if each.state == "written":
            await _queue_use(session, each.thing.id)
    writing = next((each for each in all_of_them if each.state == "writing"), None)
    if writing is not None and not await _was_cut(session, row, writing):
        return
    if row.going == "paused":
        return
    for each in await to_make(session, row.id):
        if each.state == "waiting" and (each.making is None or await is_time(session, each.making.next_try_at)):
            await _write(session, row, each, all_of_them)
            return


async def _was_cut(session: AsyncSession, row: ImportRow, writing: ToMake) -> bool:
    """Whether its run is over without an end: it is then written again."""
    assert writing.making is not None and writing.making.run_id is not None  # noqa: S101, PT018 - it is written
    run_id = writing.making.run_id
    state = await state_of(session, run_id)
    if state == "at_work":
        return False
    await in_chat.end(session, run_id)
    if state == "stopped":
        await save(session, writing.thing.id, state="waiting", run_id=None)
        await note(session, row.id, going="paused")
        return False
    await cant_write(session, writing, CUT)
    return True


async def _write(session: AsyncSession, row: ImportRow, one: ToMake, of: list[ToMake]) -> None:
    from jess.commands.importing.writing_run import write_kept  # noqa: PLC0415 - it moves this on
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415 - it uses the commands

    # No tool, no way out, and someone else's words from the start
    new = NewRun(RunKind.MODEL, "background", works_for_id=row.chat_id, tainted=True)
    run_id = await queue_run(session, write_kept, new)
    await save(session, one.thing.id, state="writing", run_id=run_id)
    done = sum(each.state in {"made", "written", "failed"} for each in of)
    await in_chat.begin(session, row, run_id, f"Writing {done + 1} of {len(of)}")


async def save(session: AsyncSession, thing_id: UUID, **values: object) -> None:
    given = {"thing_id": thing_id, "user_id": await require_user(session)} | values
    new = insert(ImportMaking).values(**given)
    await session.execute(new.on_conflict_do_update(index_elements=["thing_id"], set_=values))


async def cant_write(session: AsyncSession, one: ToMake, failure: Failure) -> None:
    """What stopped it isn't its code: it is written again later, or you are asked when that wouldn't help."""
    tries = 0 if one.making is None else one.making.tries
    if gives_up(failure, tries):
        await cant_make(session, one, failure.why)
        return
    values = {"state": "waiting", "run_id": None, "draft_id": None, "tries": tries + 1}
    await save(session, one.thing.id, **values, next_try_at=await next_time(session, tries))


async def cant_make(session: AsyncSession, one: ToMake, missing: str) -> None:
    from jess.commands.importing.making_cards import ask_about  # noqa: PLC0415 - its answers move this on

    values = {"state": "failed", "run_id": None, "draft_id": None, "missing": missing, "next_try_at": None}
    await save(session, one.thing.id, **values)
    await ask_about(session, one, missing)


async def written(session: AsyncSession, one: ToMake, draft_id: UUID) -> None:
    await save(session, one.thing.id, state="written", run_id=None, draft_id=draft_id)
    await _queue_use(session, one.thing.id)


async def _queue_use(session: AsyncSession, thing_id: UUID, wait: timedelta = timedelta(0)) -> None:
    await forget_ended(session, _USE)
    if str(thing_id) not in await queued_values(session, _USE, "thing_id"):
        await defer_at(session, await database_now(session) + wait, use_written, thing_id=str(thing_id))


@long_job(name=_USE)
async def use_written(work: Work, thing_id: str) -> None:
    """Put what was written in use, on your yes to its card, once it passed its checks on what is in use now."""
    async with work.transaction() as session:
        making = (await makings_of(session, [UUID(thing_id)])).get(UUID(thing_id))
        one = await one_to_make(session, UUID(thing_id))
        if making is None or making.draft_id is None:
            return
        if one is None:
            # You took your yes back
            await remove_draft(session, making.draft_id)
            await save(session, making.thing_id, state="waiting", draft_id=None)
            return
    client, passing = SecretsClient(get_settings().secrets), False
    try:
        await use_draft(Bench(work, client), making.draft_id)
        failure = None
    except DraftNotFoundError, DraftOutdatedError, ChecksFailedError:
        # Dropped by hand, or what is in use changed meanwhile: it is written again on that
        failure = Failure("unexpected", "What it stands on changed while I wrote it")
    except CommandError as error:
        passing, failure = _passes(error), Failure(error.code, str(error), again=False)
    finally:
        await client.close()
    async with work.transaction() as session:
        if passing:
            # What was written is as good as before: only its use is tried again
            await _queue_use(session, one.thing.id, _USE_AGAIN)
            await queue_next(session, one.import_id)
        else:
            await _used(session, one, failure, making.draft_id)


def _passes(error: CommandError) -> bool:
    """Whether it says nothing of what was written: the sandbox or the vault is away, or the library went on changing."""
    return error.status >= HTTPStatus.INTERNAL_SERVER_ERROR or isinstance(error, NotCheckedError)


async def _used(session: AsyncSession, one: ToMake, failure: Failure | None, draft_id: UUID) -> None:
    from jess.commands.importing.made import NoteMade  # noqa: PLC0415 - it reads this

    await held(session, one.import_id)
    now = await one_to_make(session, one.thing.id)
    if now is None or now.making is None or now.making.draft_id != draft_id:
        return
    if failure is None:
        await save(session, one.thing.id, state="made", draft_id=None, missing=None, next_try_at=None)
        await execute(session, NoteMade(thing_id=one.thing.id), actor=Actor.JESS)
    else:
        await remove_draft(session, draft_id)
        await cant_write(session, now, failure)
    await queue_next(session, one.import_id)


async def try_again(session: AsyncSession, one: ToMake) -> None:
    values = {"state": "waiting", "missing": None, "tries": 0, "next_try_at": await database_now(session)}
    await session.execute(update(ImportMaking).where(ImportMaking.thing_id == one.thing.id).values(**values))
    await queue_next(session, one.import_id)
