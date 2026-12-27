"""
Bringing the follow-ups up to date: what became of each card, and what no longer needs one.

After each read of a mailbox, so that an answer closes the card at once, and before the routine asks anyone again.
"""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.connections.views import read_row, vault_name
from jess.commands.decisions.templates import ANSWER, ApproveAnswer, ConfirmAnswer
from jess.commands.decisions.views import DecisionState, database_now
from jess.commands.effects.cards import matter_named
from jess.commands.layer import Actor, execute
from jess.commands.mail_follow_ups.answers import EndWait
from jess.commands.mail_follow_ups.closing import close_answered
from jess.commands.mail_follow_ups.following import follow_thread, follows, note_labels, set_follow, unfollow
from jess.commands.mail_follow_ups.standing import A_WEEK, Standing, Stands, standing
from jess.commands.mail_follow_ups.waits import follow_waits
from jess.commands.mail_replies.kept import draft_row
from jess.commands.mail_replies.leaving import discard_later
from jess.commands.mail_replies.offering import cards_of, close_cards
from jess.commands.runs.parking import UNDO_FOR
from jess.db.mail_follow_models import MailFollow
from jess.db.mail_models import EmailRow
from jess.db.models import Decision
from jess.db.time_models import Run
from shared.mail_contract import SEND_MAIL, MailLabel

# With a card, these take it away. Unknown: no label and no task follows it any more
_NO_CARD = {Stands.ANSWERED, Stands.HELD, Stands.DROPPED, Stands.OVER, Stands.UNKNOWN}


async def after_reading(
    session: AsyncSession, connection_id: UUID, found: Sequence[str], labelled: dict[MailLabel, set[str]] | None
) -> None:
    """`found`: the emails just kept, by the provider's ids. `labelled`: None when the labels can't have changed."""
    if labelled is not None:
        await note_labels(session, connection_id, labelled, await database_now(session))
    if found:
        await _end_waits(session, connection_id, found)
        await close_answered(session, connection_id, found)
    await follow_waits(session)
    await bring_up_to_date(session)


async def _end_waits(session: AsyncSession, connection_id: UUID, found: Sequence[str]) -> None:
    """Looked at as the answer is found, once: a wait you open again by an undo stays."""
    new = EmailRow.connection_id == connection_id, EmailRow.external_id.in_(found)
    for each in await follow_waits(session):
        query = select(EmailRow.id).where(*new, each.among(), ~EmailRow.sent, ~EmailRow.automatic)
        if (await session.execute(query.where(EmailRow.at > each.wait.opened_at).limit(1))).first() is not None:
            await execute(session, EndWait(wait_id=each.wait.id), actor=Actor.JESS)


async def bring_up_to_date(session: AsyncSession) -> list[tuple[MailFollow, Standing]]:
    """Every one still followed, and where it stands."""
    zone, still, over = await zone_or_utc(session), [], []
    for each in await follows(session):
        # Its run looks at the mailbox itself, and its card is seen to once it is there
        follow, writing = each, await is_writing(session, each)
        if follow.draft_id is not None and not writing:
            follow = await _settle_card(session, follow)
        stands = await standing(session, follow, zone)
        if follow.draft_id is not None and not writing and (stands.stands in _NO_CARD or _is_older(follow, stands)):
            follow = await _take_back(session, follow)
            stands = await standing(session, follow, zone)
        plain = follow.label is None and stands.wait is None and follow.wait_id is None
        done = {Stands.ANSWERED, Stands.OVER}
        if plain and stands.stands in done and follow.draft_id is None and not writing:
            over.append(follow.id)
        else:
            still.append((follow, stands))
    await unfollow(session, over)
    return still


async def is_writing(session: AsyncSession, follow: MailFollow) -> bool:
    query = select(Run.id).where(Run.id == follow.run_id, Run.status == "running")
    return follow.run_id is not None and (await session.execute(query)).first() is not None


def _is_older(follow: MailFollow, stands: Standing) -> bool:
    """You wrote in the thread since: what the card would send is no longer what to say."""
    return stands.sent is not None and follow.settled_for is not None and stands.sent.at > follow.settled_for


async def _settle_card(session: AsyncSession, follow: MailFollow) -> MailFollow:
    """What you said on its card, once Undo is no longer offered: the no is "Wait a week"."""
    assert follow.draft_id is not None  # noqa: S101 - asked by who calls
    connection = vault_name(await read_row(session, follow.connection_id))
    matters = [f"mail.draft:{follow.draft_id}", matter_named(connection, SEND_MAIL, f"draft:{follow.draft_id}")]
    query = select(Decision).where(Decision.matter_key.in_(matters)).order_by(Decision.id.desc()).limit(1)
    card = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    if card is None:
        # Its run was cut short before it asked: the draft goes, and it is tried again
        if await draft_row(session, follow.draft_id) is not None:
            await discard_later(session, follow.draft_id, None)
        await set_follow(session, follow.id, settled_for=None)
        return await _without_draft(session, follow)
    if card.state == DecisionState.OPEN:
        return follow
    if card.state == DecisionState.ANSWERED and card.answered_at is not None:
        if card.answered_at + UNDO_FOR > await database_now(session):
            return follow
        answer = ANSWER.validate_python(card.answer)
        if isinstance(answer, ApproveAnswer) and answer.reason is not None:
            # Its chat changes the draft, and asks again
            return follow
        said_no = isinstance(answer, ApproveAnswer) and not answer.approved
        if said_no or (isinstance(answer, ConfirmAnswer) and not answer.confirmed):
            await set_follow(session, follow.id, snoozed_until=card.answered_at + A_WEEK)
    return await _without_draft(session, follow)


async def _take_back(session: AsyncSession, follow: MailFollow) -> MailFollow:
    """Nothing is to be sent any more: the card closes, and Jess's draft leaves the mailbox unless you edited it."""
    assert follow.draft_id is not None  # noqa: S101 - asked by who calls
    row = await draft_row(session, follow.draft_id)
    cards = await cards_of(session, row) if row is not None else []
    if row is not None and cards:
        await close_cards(session, row)
        await discard_later(session, row.id, cards[0].id)
        # It was never answered: once nothing holds it any more, it may be asked again
        await set_follow(session, follow.id, settled_for=None)
    return await _without_draft(session, follow)


async def _without_draft(session: AsyncSession, follow: MailFollow) -> MailFollow:
    await set_follow(session, follow.id, draft_id=None)
    await session.refresh(follow)
    return follow


async def note_asks(session: AsyncSession, email: EmailRow, *, asks: bool) -> None:
    """Whether an email of yours waits for an answer: its thread is then followed."""
    email.asks = asks
    await session.flush()
    if asks:
        await follow_thread(session, email.connection_id, email.thread_id)
