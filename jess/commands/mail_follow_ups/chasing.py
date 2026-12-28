"""
Asking again (features §13): one run writes the follow-up in the same thread, and shows it on a card.

It never sends by itself, whatever your rules say. The mailbox is read just before writing, and again just before the
card: an answer that came in between leaves no card.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.connections.views import read_row
from jess.commands.decisions.views import database_now
from jess.commands.layer import CommandError
from jess.commands.mail.drafts import delete_draft
from jess.commands.mail.opening import open_mail
from jess.commands.mail.threads import in_thread
from jess.commands.mail_follow_ups.following import follow_of, set_follow
from jess.commands.mail_follow_ups.standing import Stands, standing
from jess.commands.mail_follow_ups.waits import waits_to_ask
from jess.commands.mail_replies.kept import open_in
from jess.commands.mail_replies.leaving import let_go
from jess.commands.mail_replies.offering import offer
from jess.commands.mail_replies.sending import SendEmail
from jess.commands.mail_replies.wanted import Wish
from jess.commands.mail_replies.writing import write_email
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.item_models import WaitingOn
from jess.db.mail_follow_models import MailFollow
from jess.db.mail_models import EmailRow
from jess.providers.mail import DraftChangedError, Headers
from jess.providers.problems import ProviderError
from shared.sign_in_contract import Permission

_ANSWERED = Outcome(result=RunResult.SILENT, output="They answered meanwhile")


@dataclass(frozen=True)
class _Chase:
    follow: MailFollow
    since: datetime
    # The last email that isn't a machine's. None: there is none to answer yet
    email: EmailRow | None
    say: str


async def start_chasing(session: AsyncSession, follow: MailFollow) -> bool:
    account = await read_row(session, follow.connection_id)
    if not (account.mail and Permission.MAIL_DRAFTS.value in account.granted):
        return False
    # A draft of yours or Jess's for this thread waits for you already
    if follow.thread_id and await open_in(session, follow.connection_id, follow.thread_id) is not None:
        return False
    run_id = await queue_run(session, write_follow_up, NewRun(RunKind.MODEL, "background", tainted=True))
    await set_follow(session, follow.id, run_id=run_id)
    return True


@agent_job(name="mail.chase_run")
async def write_follow_up(held: HeldRun) -> Outcome:
    from jess.ai.failures import ModelCallError  # noqa: PLC0415 - `jess.ai` uses the commands

    if (chase := await _chase(held)) is None:
        return _ANSWERED
    try:
        if await _is_answered(held, chase):
            return _ANSWERED
        to = None if chase.email is not None else (chase.follow.address or "",)
        effect = await write_email(
            held, Wish(connection_id=chase.follow.connection_id, say=chase.say, email=chase.email, to=to, chase=True)
        )
        assert effect is not None  # noqa: S101 - it was asked for, and there was no draft
        await _note(held, chase, effect)
        if await _is_answered(held, chase) or await _chase(held, asked=True) is None:
            await _throw_away(held, chase, effect)
            return _ANSWERED
        acted = await offer(held, effect)
    except (ProviderError, ModelCallError) as error:
        output = f"No follow-up was written: {type(error).__name__}. It is tried again"
        return Outcome(result=RunResult.FAILED, output=output)
    except CommandError as error:
        # Such as a thread that seems to give orders: trying again wouldn't change it
        async with held.work().transaction() as session:
            await set_follow(session, chase.follow.id, settled_for=await database_now(session), draft_id=None)
        return Outcome(result=RunResult.FAILED, output=f"No follow-up was written. {error}")
    return Outcome(result=RunResult.DELIVER, output=f"Wrote a follow-up: {acted.state}")


async def _chase(held: HeldRun, *, asked: bool = False) -> _Chase | None:
    """None: it isn't to be asked again any more. `asked`: this very run is why it is settled."""
    async with held.record.transaction() as session:
        if (follow := await follow_of(session, held.id)) is None:
            return None
        zone = await zone_or_utc(session)
        stands = await standing(session, follow, zone)
        wanted = {Stands.WAITING, Stands.SETTLED} if asked else {Stands.WAITING}
        if stands.stands not in wanted or stands.since is None:
            return None
        email = None
        if follow.thread_id is not None:
            query = select(EmailRow).where(in_thread(follow.connection_id, follow.thread_id), ~EmailRow.automatic)
            query = query.order_by(EmailRow.at.desc(), EmailRow.id.desc()).limit(1)
            email = (await session.execute(query)).scalar_one_or_none()
        if email is None and follow.address is None:
            return None
        waits = list[WaitingOn]()
        if stands.wait is not None and stands.due is not None:
            waits = await waits_to_ask(session, follow, max(stands.due, await database_now(session)), zone)
        return _Chase(
            follow, stands.since, email, say_again([each.what for each in waits], in_thread=email is not None)
        )


def say_again(waits: Sequence[str], *, in_thread: bool) -> str:
    """What the writer is told. `waits`: what the user waits for; `in_thread`: there are emails to go on from."""
    what = f"The user still waits for this: {'; '.join(waits)}. " if waits else ""
    if not in_thread:
        return f"{what}Ask for it, shortly and kindly."
    return (
        f"{what}Nobody answered yet. Ask again, in two or three short and kind sentences, for what the user still "
        "waits for in this thread. Blame nobody, and add nothing new."
    )


async def _is_answered(held: HeldRun, chase: _Chase) -> bool:
    """As the mailbox itself says now: Jess may not have found it yet."""
    follow = chase.follow
    async with held.record.transaction() as session:
        mail = await open_mail(session, held.client, follow.connection_id)
    found: list[Headers] = []
    if follow.thread_id is not None and (thread := await mail.read_thread(follow.thread_id)) is not None:
        found += [each.headers for each in thread.emails]
    if follow.address is not None:
        found += await mail.search(f"from:{follow.address} after:{int(chase.since.timestamp())}", 5)
    return any(not each.sent and not each.automatic and each.at > chase.since for each in found)


async def _note(held: HeldRun, chase: _Chase, effect: SendEmail) -> None:
    """Before it is asked: cut short, the draft without a card is taken away, and it is tried again (`keeping`)."""
    async with held.work().transaction() as session:
        values = {"draft_id": effect.draft_id, "settled_for": await database_now(session)}
        if chase.email is None:
            values["thread_id"] = effect.thread_id
        await set_follow(session, chase.follow.id, **values)


async def _throw_away(held: HeldRun, chase: _Chase, effect: SendEmail) -> None:
    async with held.work().transaction() as session:
        await set_follow(session, chase.follow.id, draft_id=None, settled_for=None)
        try:
            await delete_draft(session, held.client, effect.draft_id)
        except DraftChangedError:
            await let_go(session, effect.draft_id)
