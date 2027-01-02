"""
What an import from an app does next, until all of the app is read (tech §4.8): one run at a time, for one app.

Looked at when you ask, once a run ended, and every minute from the worker's loop with the other imports: a run cut with
its process, or an app that wanted to be left alone, goes on where it was. Whoever moves one holds its chat's row, then
the import's, as for any import (`jess.commands.importing.moving`).
"""

from datetime import timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.importing import in_chat
from jess.commands.importing.moving import held, is_time, state_of
from jess.commands.importing.starting import start
from jess.commands.imports.views import ImportState
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.policy import BACKOFF
from jess.commands.secrets.client import SecretsClient
from jess.commands.sources.queueing import Failure
from jess.db.import_app_models import ImportApp
from jess.db.import_models import ImportRow
from jess.jobs import Work, long_job
from jess.settings import get_settings

# In a row, without anything more read: then it waits for you
_MOST_TRIES = 8
_CUT = Failure("cut", "I was cut off before the end")


async def reading_of(session: AsyncSession, run_id: UUID) -> ImportApp | None:
    query = select(ImportApp).where(ImportApp.run_id == run_id)
    return (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()


async def being_read(session: AsyncSession) -> list[UUID]:
    """Those whose app isn't read to its end, and that you didn't pause."""
    query = select(ImportRow.id).join(ImportApp, ImportApp.import_id == ImportRow.id)
    query = query.where(ImportRow.state == ImportState.FETCHING, ImportRow.delete_asked.is_(False))
    return list(await session.scalars(query.where(ImportApp.paused.is_(False)).order_by(ImportRow.id)))


async def go_on_reading(session: AsyncSession, import_id: UUID) -> None:
    """Start its next run, unless one is at work or it isn't time."""
    from jess.commands.from_apps.fetch_run import read_from_app  # noqa: PLC0415 - it moves the import on
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415 - it uses the commands
    from jess.tools.grants import grants_for  # noqa: PLC0415 - tools use the commands

    row = await held(session, import_id)
    app = await session.get_one(ImportApp, import_id, populate_existing=True)
    if row.state != ImportState.FETCHING or row.delete_asked or app.paused:
        return
    if app.run_id is not None:
        state = await state_of(session, app.run_id)
        if state == "at_work":
            return
        await in_chat.end(session, app.run_id)
        if state == "stopped":
            await note_app(session, import_id, run_id=None, paused=True)
            return
        await cant_read(session, app, _CUT, seconds=0, went_on=False)
        if (await session.get_one(ImportApp, import_id, populate_existing=True)).paused:
            return
    elif not await is_time(session, app.next_try_at):
        return
    # Tainted: whoever writes in the app may have written it. Its only tools are the four of its script
    grants = grants_for(RunKind.AGENT, "import_app")
    new = NewRun(RunKind.AGENT, "background", grants, works_for_id=row.chat_id, tainted=True)
    run_id = await queue_run(session, read_from_app, new)
    await note_app(session, import_id, run_id=run_id)
    await in_chat.begin(session, row, run_id, "Reading what is there")


async def cant_read(
    session: AsyncSession, app: ImportApp, failure: Failure, *, seconds: int | None, went_on: bool
) -> None:
    """Note it, for its next try. After too many that brought nothing, or when none would help, it waits for you."""
    # Before the row changes
    run_id, tries = app.run_id, 0 if went_on else app.tries + 1
    if failure.code == "models_rest":
        # It brings nothing, and ends by itself: it isn't a try
        tries = app.tries
    wait = BACKOFF[min(max(tries, 1), len(BACKOFF)) - 1] if seconds is None else timedelta(seconds=min(seconds, 86_400))
    next_try = await database_now(session) + wait
    ends = not failure.again or tries >= _MOST_TRIES
    values = {"stuck": failure.code, "stuck_why": failure.why, "tries": tries, "next_try_at": next_try}
    await note_app(session, app.import_id, run_id=None, paused=ends, **values)
    if ends and run_id is not None and (chat_id := await in_chat.hold(session, app.import_id)) is not None:
        said = f"I stopped reading it: {failure.why}. What I read so far is kept. Tell me to go on when it can work."
        await in_chat.say(session, chat_id, run_id, said)


async def note_app(session: AsyncSession, import_id: UUID, **values: object) -> None:
    await session.execute(update(ImportApp).where(ImportApp.import_id == import_id).values(**values))


@long_job(name="imports.start_read")
async def start_read(work: Work, import_id: str) -> None:
    """Once the app was read and compared: gone through at once, or said when nothing in it is new."""
    client = SecretsClient(get_settings().secrets)
    try:
        async with work.transaction() as session:
            row = await held(session, UUID(import_id))
            if row.state != ImportState.READY or row.going is not None:
                return
            source, chat_id, run_id = row.source, row.chat_id, await in_chat.last_run(session, row.id)
            nothing = await start(session, client, row.id) == "nothing_new"
            if nothing and chat_id is not None and run_id is not None:
                await in_chat.say(session, chat_id, run_id, f"Nothing in {source} is new since the last time.")
    finally:
        await client.close()
