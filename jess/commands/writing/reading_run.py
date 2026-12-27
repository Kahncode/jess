"""
The run that reads emails you sent, before the interview (features §14, D145): one typed answer, with no tools.

They are your own words, by the provider's mark that you sent them, without what they quote. All the run leaves is what
it saw of how you write, for the interview to ask you about: it may use no command, and the page is yours to change.
No email is kept, nor given to the interview. How to work with you and the core facts are left out: they say what your
life is about, which the page never does.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.views import database_now
from jess.commands.layer import CommandError
from jess.commands.mail.opening import open_mail
from jess.commands.models.roles import Role
from jess.commands.people.from_mail import own_addresses
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.settings import read_settings
from jess.commands.writing.facts import Letters, name_words
from jess.commands.writing.kept import read_page
from jess.commands.writing.recipient import spoken_to
from jess.commands.writing.sampling import SentText, read_sent, spread
from jess.commands.writing.seen import Checking, HabitsRead, SeenPart, told
from jess.db.connection_models import Connection
from jess.db.writing_models import WritingInterview
from jess.providers.problems import ProviderError
from jess.settings import get_settings


@dataclass(frozen=True)
class _Yours:
    addresses: frozenset[str]
    # The words of your name
    name: set[str]
    parts: list[str]
    assistant: str


@agent_job(name="writing.read_sent")
async def read_sent_emails(held: HeldRun) -> Outcome:
    sent, failed = await _sent(held)
    chosen = spread(sent)
    if not chosen:
        output = "The mailbox couldn't be read" if failed else "There is no email to learn from"
        return Outcome(result=RunResult.FAILED if failed else RunResult.SILENT, output=output)
    try:
        seen = await _read(held, chosen)
    except CommandError as error:
        return Outcome(result=RunResult.FAILED, output=str(error))
    values = {"seen": [each.model_dump(mode="json") for each in seen], "emails": len(chosen)}
    async with held.work().transaction() as session:
        mine = WritingInterview.reading_run_id == held.id
        await session.execute(update(WritingInterview).where(mine).values(**values))
    return Outcome(result=RunResult.SILENT, output=f"Emails read: {len(chosen)}")


async def _sent(held: HeldRun) -> tuple[list[SentText], bool]:
    """From every account with its mail on. One that can't be read leaves the others."""
    async with held.record.transaction() as session:
        accounts = (
            await session.execute(select(Connection.id).where(Connection.mail).order_by(Connection.id))
        ).scalars()
        now = await database_now(session)
        accounts = accounts.all()
    found, failed = list[SentText](), False
    for each in accounts:
        try:
            async with held.record.transaction() as session:
                mail = await open_mail(session, held.client, each)
            found += await read_sent(mail, each, now)
        except ProviderError:
            failed = True
    return found, failed


async def _yours(session: AsyncSession) -> _Yours:
    addresses = await own_addresses(session)
    settings = await read_settings(session)
    return _Yours(
        addresses,
        name_words([settings.name or ""]),
        [each.name for each in (await read_page(session)).every()],
        await assistant_name(session, get_settings().data.root),
    )


async def _read(held: HeldRun, chosen: Sequence[SentText]) -> list[SeenPart]:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415

    async with held.record.transaction() as session:
        yours = await _yours(session)
    headers = [each.email.headers for each in chosen]
    senders = [each.sender for each in headers if each.sender]
    own = yours.addresses | {each.address.lower() for each in senders}
    own_name = yours.name | name_words(each.name for each in senders)
    accounts = {f"A{at}": each for at, each in enumerate(dict.fromkeys(one.connection_id for one in chosen), start=1)}
    readers = {each: f"P{at}" for at, each in enumerate(dict.fromkeys(one.to for one in chosen), start=1)}
    by_account = {each: label for label, each in accounts.items()}
    emails = [(by_account[each.connection_id], readers[each.to], each.language, each.text) for each in chosen]
    checking = Checking(Letters([each.text for each in chosen], spoken_to(headers, own), own_name), accounts)
    user_id = held.record.user_id
    assert user_id is not None  # noqa: S101 - a run is someone's
    model = await ModelCalls(held.record.database, held.client).model(user_id, Purpose(Role.SUMMARIES, run_id=held.id))
    instructions = prompt("how-they-write", yours.assistant)
    said = await structured(model, instructions, told(emails, yours.parts), HabitsRead, checking.problem)
    return checking.kept(said)
