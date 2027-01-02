"""
"Sort new mail" (tech §3.1, §5.1): every 15 minutes, one run for each account with something to sort.

With nothing new it is skipped, and no model is called. What a spending limit, a failure or a restart held back is
still to sort: the next time takes it up.
"""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.first import try_first
from jess.commands.decisions.views import database_now
from jess.commands.injection.strangers import carry_over, is_late
from jess.commands.mail_meetings.waiting import accounts_with_meetings
from jess.commands.mail_sorting.daily import ask_about_the_day, is_day_due
from jess.commands.mail_sorting.filing import is_filing_due
from jess.commands.mail_sorting.waiting import accounts_waiting
from jess.commands.models.places import NEEDS_PLACE
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.registry import Outcome, Routine, RunResult, Source, register_routine
from jess.db.connection_models import Connection
from jess.db.mail_models import Mailbox
from jess.db.time_models import Run

NAME = "mail.sort"
_EVERY = timedelta(minutes=15)


async def _accounts(session: AsyncSession, now: datetime) -> set[UUID]:
    """Those whose mailbox has something to do: emails to sort, a meeting to look at, or emails to file."""
    boxes = select(Mailbox.connection_id).join(Connection, Connection.id == Mailbox.connection_id)
    there = set((await session.execute(boxes.where(Connection.mail))).scalars())
    waiting = await accounts_waiting(session) | await accounts_with_meetings(session)
    return {each for each in there if each in waiting or await is_filing_due(session, each, now)}


async def _marker(session: AsyncSession) -> str | None:
    """Unchanged while there is nothing to do: the run is then skipped."""
    now = await database_now(session)
    if await _accounts(session, now) or await is_day_due(session, now) or await is_late(session):
        return None
    return "nothing"


async def _script(session: AsyncSession) -> Outcome:
    now = await database_now(session)
    if await is_late(session):
        await carry_over(session)
    accounts = await _accounts(session, now)
    started = [each for each in sorted(accounts) if await start_sorting(session, each)]
    # What came before the evening is sorted first
    if not accounts and await is_day_due(session, now):
        await ask_about_the_day(session, now)
    if not started:
        return Outcome(result=RunResult.SILENT, output="No new mail to sort")
    count = "one account" if len(started) == 1 else f"{len(started)} accounts"
    return Outcome(result=RunResult.PROGRESS, output=f"Sorting the new mail of {count}")


async def start_sorting(session: AsyncSession, connection_id: UUID) -> bool:
    """One run of an account at a time."""
    from jess.commands.mail_sorting.sorting_run import sort_mail  # noqa: PLC0415 - it uses models, which use commands
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415

    box = select(Mailbox.sorting_run_id).where(Mailbox.connection_id == connection_id)
    going = exists().where(Run.id == box.scalar_subquery(), Run.status == "running")
    if (await session.execute(select(going))).scalar_one():
        return False
    # Someone else's words, read with no tools (tech §1.3)
    new = NewRun(RunKind.MODEL, "background", tainted=True)
    run_id = await queue_run(session, sort_mail, new)
    await session.execute(update(Mailbox).where(Mailbox.connection_id == connection_id).values(sorting_run_id=run_id))
    return True


ROUTINE = register_routine(
    Routine(
        name=NAME,
        label="the sorting of new mail",
        script=_script,
        next_time=lambda after: after + _EVERY,
        needs=(NEEDS_PLACE,),
        sources=(Source(name="mail_to_sort", marker=_marker),),
        calls_model=True,
    )
)


async def turn_on(session: AsyncSession, now: datetime) -> None:
    """Once a mailbox was read whole, with nobody asking for it. Turned off afterwards, it stays off."""
    if (await session.execute(select(Mailbox.connection_id).where(Mailbox.complete_at.is_not(None)).limit(1))).first():
        await try_first(session, ROUTINE, now)
