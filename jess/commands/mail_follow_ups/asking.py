"""
Which of your emails wait for an answer (features §13): one typed answer for each, from a run with no tools (tech §1.3).

Only the last email of a thread, sent lately: any other has its answer, or was let go.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict
from sqlalchemy import Select, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.assistant import assistant_name
from jess.commands.calendars.days import zone_or_utc
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.beside import FoundIn
from jess.commands.decisions.views import database_now
from jess.commands.injection.checked import Verdict
from jess.commands.layer import CommandError
from jess.commands.mail.opening import open_mail
from jess.commands.mail_follow_ups.keeping import note_asks
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.connection_models import Connection
from jess.db.mail_models import EmailRow, Mailbox, MailDraftRow
from jess.db.time_models import Run
from jess.providers.problems import ProviderError
from jess.settings import get_settings
from shared.sign_in_contract import Permission

NAME = "mail.follow_up"
_RECENT = timedelta(days=3)
_AT_ONCE, _LENGTH = 10, 6_000


class SentRead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    number: int
    waits_for_answer: bool


class SentMail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    emails: list[SentRead]


def _to_look_at(now: datetime) -> Select[EmailRow]:
    later = aliased(EmailRow)
    in_it = later.connection_id == EmailRow.connection_id, later.thread_id == EmailRow.thread_id
    return (
        select(EmailRow)
        .join(Connection, Connection.id == EmailRow.connection_id)
        .where(Connection.mail, Connection.granted.contains([Permission.MAIL_READ.value]))
        .where(EmailRow.sent, EmailRow.asks.is_(None), EmailRow.at >= now - _RECENT)
        .where(or_(func.cardinality(EmailRow.to_addresses) > 0, func.cardinality(EmailRow.cc_addresses) > 0))
        .where(~exists().where(*in_it, later.at > EmailRow.at, ~later.automatic))
    )


async def note_follow_ups(session: AsyncSession, now: datetime) -> None:
    """A follow-up of Jess's that left asks again: nobody has to be asked whether it does."""
    chased = exists().where(
        MailDraftRow.connection_id == EmailRow.connection_id,
        MailDraftRow.sent_id == EmailRow.external_id,
        MailDraftRow.chase,
    )
    for email in (await session.execute(_to_look_at(now).where(chased))).scalars().all():
        await note_asks(session, email, asks=True)


async def accounts_to_ask(session: AsyncSession, now: datetime) -> set[UUID]:
    query = _to_look_at(now).with_only_columns(EmailRow.connection_id).distinct()
    return set((await session.execute(query)).scalars())


async def start_asking(session: AsyncSession, connection_id: UUID) -> bool:
    """One run of an account at a time."""
    box = select(Mailbox.asking_run_id).where(Mailbox.connection_id == connection_id)
    going = exists().where(Run.id == box.scalar_subquery(), Run.status == "running")
    if (await session.execute(select(going))).scalar_one():
        return False
    # What you wrote may quote someone else
    run_id = await queue_run(session, read_sent, NewRun(RunKind.MODEL, "background", tainted=True))
    await session.execute(update(Mailbox).where(Mailbox.connection_id == connection_id).values(asking_run_id=run_id))
    return True


@agent_job(name="mail.asks_run")
async def read_sent(held: HeldRun) -> Outcome:
    from jess.ai.failures import ModelCallError  # noqa: PLC0415 - `jess.ai` uses the commands

    held.routine = NAME
    async with held.record.transaction() as session:
        query = select(Mailbox.connection_id).where(Mailbox.asking_run_id == held.id)
        connection_id = (await session.execute(query)).scalar_one_or_none()
        query = _to_look_at(await database_now(session)).where(EmailRow.connection_id == connection_id)
        rows = (await session.execute(query.order_by(EmailRow.at).limit(_AT_ONCE))).scalars().all()
    if connection_id is None or not rows:
        return Outcome(result=RunResult.SILENT, output="Nothing you sent is left to look at")
    try:
        asks = await _read(held, connection_id, rows)
    except (ProviderError, ModelCallError, CommandError) as error:
        why = str(error) if isinstance(error, CommandError) else "The mailbox couldn't be read"
        return Outcome(result=RunResult.FAILED, output=f"{why}. What you sent is looked at again later")
    return Outcome(result=RunResult.SILENT, output=f"Looked at {len(rows)} emails you sent: {asks} wait for an answer")


async def _read(held: HeldRun, connection_id: UUID, rows: Sequence[EmailRow]) -> int:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - the agents use the commands
    from jess.ai.client import ModelCalls  # noqa: PLC0415 - as above
    from jess.outside.reader import Material, read_several  # noqa: PLC0415 - as above

    async with held.record.transaction() as session:
        mail, zone = await open_mail(session, held.client, connection_id), await zone_or_utc(session)
        name = await assistant_name(session, get_settings().data.root)
        space_id = (await session.execute(select(Connection.space_id).where(Connection.id == connection_id))).scalar()
    there: list[EmailRow] = []
    materials: list[Material] = []
    for row in rows:
        email = await mail.read_email(row.external_id)
        words = "\n".join(each.text for each in email.text if each.yours).strip()[:_LENGTH] if email else ""
        if not words:
            await _note(held, row, asks=False)
            continue
        found_in = FoundIn(place="email", id=row.id, name=row.subject)
        there.append(row)
        materials.append(Material(found_in, label_of(row.at, zone), words_of(row.subject, words)))
    if not materials:
        return 0
    user_id = held.record.user_id
    assert user_id is not None  # noqa: S101 - a run is someone's
    purpose = Purpose(Role.CLASSIFIER, space_id=space_id, routine=NAME, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user_id, purpose)
    answer, verdicts = await read_several(
        held, model, prompt("sent-mail", name), materials, SentMail, beside="", problem=problem
    )
    waits = {each.number for each in answer.emails if each.waits_for_answer} if answer else set[int]()
    for number, (row, verdict) in enumerate(zip(there, verdicts, strict=True)):
        # One that couldn't be checked is looked at again
        if verdict in {Verdict.CLEAR, Verdict.HELD}:
            await _note(held, row, asks=number in waits)
    return len(waits)


def label_of(at: datetime, zone: ZoneInfo) -> str:
    return f"Email the user sent on {at.astimezone(zone):%A %Y-%m-%d}"


def words_of(subject: str, text: str) -> str:
    return f"Subject: {subject}\n\n{text}"


def problem(answer: SentMail, numbers: Sequence[int]) -> str | None:
    if sorted(each.number for each in answer.emails) != list(numbers):
        return f"Give one answer for each email, by its number: {list(numbers)}"
    return None


async def _note(held: HeldRun, row: EmailRow, *, asks: bool) -> None:
    async with held.work().transaction() as session:
        email = await session.get(EmailRow, row.id)
        if email is not None and email.asks is None:
            await note_asks(session, email, asks=asks)
