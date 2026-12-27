"""
The run that sorts an account's new mail (tech §1.3, §4.2): the reader, tainted, with no tools and no grant.

A few emails go in one call, each checked for orders to Jess first and cut to a length. Code carries out the typed
answer: what each came to, then the tasks as proposals, in one transaction with it, so a run cut short leaves an email
either sorted or still to sort. The run may use the commands named here and no other, whatever the emails say.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic_ai.models import Model
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.agreement.texts import how_to_work
from jess.commands.brain.core import core_facts
from jess.commands.calendars.days import zone_or_utc
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.beside import FoundIn
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.views import database_now
from jess.commands.going_through.offering import offer_to_go_through
from jess.commands.injection.checked import Verdict, digest_of
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.mail.opening import open_mail
from jess.commands.mail.organizing import own_labels
from jess.commands.mail_meetings.looking import look_at_meetings
from jess.commands.mail_meetings.waiting import note_meeting
from jess.commands.mail_replies.replies import offer_replies
from jess.commands.mail_sorting.filing import file_away
from jess.commands.mail_sorting.learning import corrections_for, told_of
from jess.commands.mail_sorting.proposing import ProposeFromMail
from jess.commands.mail_sorting.reading import Beside, CallsFor, EmailRead, MailRead, label_of, problem, words_of
from jess.commands.mail_sorting.routine import NAME
from jess.commands.mail_sorting.waiting import note_sorted, to_sort
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.settings import read_settings
from jess.db.connection_models import Connection
from jess.db.mail_models import EmailRow, Mailbox
from jess.db.user import require_user
from jess.providers.mail import Email, MailProvider
from jess.providers.problems import ProviderError
from jess.settings import get_settings
from shared.sign_in_contract import Permission

# In one call, and in one run: the next one goes on
_AT_ONCE, _MOST = 10, 100
_COMMANDS = frozenset({ProposeFromMail.command, RaiseDecision.command})


@dataclass(frozen=True)
class _Account:
    id: UUID
    space_id: UUID
    mail: MailProvider
    # The user's labels, by the short name the model is told, with the provider's id and the name
    labels: dict[str, tuple[str, str]] | None
    instructions: str
    model: Model


@dataclass(frozen=True)
class _Letter:
    """An email as a model reads it."""

    row: EmailRow
    label: str
    words: str


@agent_job(name="mail.sort_run")
async def sort_mail(held: HeldRun) -> Outcome:
    from jess.ai.failures import ModelCallError  # noqa: PLC0415 - `jess.ai` uses the commands

    counted = _Counted()
    # What it costs, the checks for orders included, is the routine's, as is its limit
    held.routine = NAME
    try:
        if (account := await _open(held)) is None:
            return Outcome(result=RunResult.SILENT, output="Its mail was turned off")
        await _sort_all(held, account, counted)
        await look_at_meetings(held, account.id, account.mail, account.model)
        now = await _now(held)
        await file_away(held, account.id, now)
        await offer_replies(held, account.id, now)
    except (ProviderError, ModelCallError, CommandError) as error:
        why = str(error) if isinstance(error, CommandError) else "The mailbox couldn't be read"
        return Outcome(result=RunResult.FAILED, output=f"{counted}. {why}. The rest waits")
    if held.unchecked:
        output = f"{counted}. Some couldn't be checked for orders to me: they wait"
        return Outcome(result=RunResult.FAILED, output=output)
    return Outcome(result=RunResult.DELIVER if counted.sorted else RunResult.SILENT, output=str(counted))


@dataclass
class _Counted:
    sorted: int = 0
    for_you: int = 0

    def __str__(self) -> str:
        return f"Sorted {self.sorted} emails, {self.for_you} for you"


async def _now(held: HeldRun) -> datetime:
    async with held.record.transaction() as session:
        return await database_now(session)


async def _open(held: HeldRun) -> _Account | None:
    """The mailbox this run is for, and all that is the same for each call."""
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.tools.loaded import CORE_LOADED, Loaded, record_sources  # noqa: PLC0415 - tools use the commands

    async with held.record.transaction() as session:
        query = select(Mailbox.connection_id, Connection.space_id)
        query = query.join(Connection, Connection.id == Mailbox.connection_id)
        found = (await session.execute(query.where(Mailbox.sorting_run_id == held.id, Connection.mail))).one_or_none()
        if found is None:
            return None
        connection_id, space_id = found
        mail = await open_mail(session, held.client, connection_id)
        organize = select(Connection.mail_organize & Connection.granted.contains([Permission.MAIL_ORGANIZE.value]))
        labels = None
        if (await session.execute(organize.where(Connection.id == connection_id))).scalar_one():
            own = await own_labels(session, held.client, connection_id)
            labels = {f"L{number}": (each.external_id, each.name) for number, each in enumerate(own, start=1)}
        core, name = await core_facts(session), await assistant_name(session, get_settings().data.root)
        loaded = Loaded(untrusted=True)
        loaded.pages |= CORE_LOADED if core else {}
        await record_sources(session, held.id, loaded)
        parts = (prompt("sort-mail", name), await how_to_work(session, space_id), core)
        user_id = await require_user(session)
    purpose = Purpose(Role.CLASSIFIER, space_id=space_id, routine=NAME, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user_id, purpose)
    return _Account(connection_id, space_id, mail, labels, "\n\n".join(each for each in parts if each), model)


async def _sort_all(held: HeldRun, account: _Account, counted: _Counted) -> None:
    async with held.record.transaction() as session:
        rows = await to_sort(session, account.id, _MOST)
    for start in range(0, len(rows), _AT_ONCE):
        await _sort_some(held, account, rows[start : start + _AT_ONCE], counted)


async def _sort_some(held: HeldRun, account: _Account, rows: Sequence[EmailRow], counted: _Counted) -> None:
    letters: list[_Letter] = []
    async with held.record.transaction() as session:
        zone = await zone_or_utc(session)
    for row in rows:
        email = await account.mail.read_email(row.external_id)
        if email is None:
            async with held.work().transaction() as session:
                await note_sorted(session, row.id, await database_now(session), "gone")
            continue
        label = label_of(row.at, zone, automatic=email.headers.automatic, attachments=len(email.attachments))
        letters.append(_Letter(row, label, _words(row, email)))
    if letters:
        await _read(held, account, letters, counted)


def _words(row: EmailRow, email: Email) -> str:
    sender = f"{row.sender_name} ({row.sender})" if row.sender else row.sender_name
    return words_of(sender, row.subject, "\n".join(each.text for each in email.text))


async def _read(held: HeldRun, account: _Account, letters: Sequence[_Letter], counted: _Counted) -> None:
    """Read them together, and one by one when the model refuses them, or its answer doesn't hold twice."""
    from jess.ai.failures import InvalidOutputError, RequestRefusedError  # noqa: PLC0415 - `jess.ai` uses the commands
    from jess.outside.reader import Material, read_several  # noqa: PLC0415 - as above

    beside, unchecked = await _beside(held, account, letters), held.unchecked
    materials = [
        Material(
            FoundIn(place="email", id=each.row.id, name=each.row.subject, who=each.row.sender), each.label, each.words
        )
        for each in letters
    ]
    try:
        answer, verdicts = await read_several(
            held,
            account.model,
            account.instructions,
            materials,
            MailRead,
            beside=beside.told(),
            problem=lambda said, numbers: problem(said, numbers, beside),
        )
    except InvalidOutputError, RequestRefusedError:
        # Each is read alone, or noted: a check refused here leaves none of them waiting
        held.unchecked = unchecked
        if len(letters) > 1:
            for each in letters:
                await _read(held, account, [each], counted)
            return
        async with held.work().transaction() as session:
            await note_sorted(session, letters[0].row.id, await database_now(session), "unreadable")
        return
    by_number = {each.number: each for each in answer.emails} if answer else {}
    async with held.work(_COMMANDS).transaction() as session:
        now = await database_now(session)
        for number, (letter, verdict) in enumerate(zip(letters, verdicts, strict=True)):
            if verdict is Verdict.HELD:
                await note_sorted(session, letter.row.id, now, "held_back", digest=digest_of(letter.words))
            elif verdict is Verdict.CLEAR:
                await _carry_out(session, account, letter.row, by_number[number], counted)


async def _beside(held: HeldRun, account: _Account, letters: Sequence[_Letter]) -> Beside:
    from jess.outside.markers import marked  # noqa: PLC0415 - as in `_read`

    async with held.record.transaction() as session:
        known = [told_of(each) for each in await corrections_for(session, [each.row for each in letters])]
        now, zone, locale = (
            await database_now(session),
            await zone_or_utc(session),
            (await read_settings(session)).locale,
        )
    # Each was checked with its whole email before you could correct it
    corrected = [f"- {marked(words, held.mark)}: {said}" for words, said in known]
    labels = None if account.labels is None else {ref: name for ref, (_, name) in account.labels.items()}
    return Beside(now, zone, locale, labels, corrected)


async def _carry_out(
    session: AsyncSession, account: _Account, row: EmailRow, read: EmailRead, counted: _Counted
) -> None:
    label = account.labels[read.label][0] if account.labels and read.label else None
    if account.labels is None:
        read = read.model_copy(update={"archive": False})
    if not row.automatic:
        read = read.model_copy(update={"back_on": None})
    if not await note_sorted(session, row.id, await database_now(session), "sorted", read=read, label=label):
        return
    counted.sorted, counted.for_you = counted.sorted + 1, counted.for_you + read.needs_user
    settles = CallsFor.MEETING in read.calls_for
    if settles or read.proposes_time:
        await note_meeting(session, row, settles=settles)
    if read.to_do:
        said = f"{row.sender_name or row.sender or 'Someone'}: {row.subject}"
        readings = tuple(each.reading(said) for each in read.to_do)
        answers = tuple(each.answers for each in read.to_do)
        proposed = ProposeFromMail(email_id=row.id, readings=readings, answers=answers)
        await execute(session, proposed, actor=Actor.JESS)
    if read.several:
        await offer_to_go_through(session, row)
