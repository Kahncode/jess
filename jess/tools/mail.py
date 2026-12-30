"""
The tools on the user's mail (features §14): finding an email, writing one, and handing over a message Jess can't send.

Only a chat has them: a draft is written because you asked. The model says what to say, and the `drafting` role writes
it. Whom it goes to, what it answers and what it carries are found by code, and sending it is an effect: it leaves by
your rule, or after your yes to all of it.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import String, cast, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.raising import RaiseDecision
from jess.commands.effects.emails import EmailTold, ThreadRef
from jess.commands.effects.requesting import RequestEffect
from jess.commands.items.common import get_item
from jess.commands.mail_replies.hand_off import hand_off, handed_over
from jess.commands.mail_replies.kept import draft_row, left_open, open_in
from jess.commands.mail_replies.offering import offer
from jess.commands.mail_replies.wanted import CantWriteError, Wish, held_files
from jess.commands.mail_replies.writing import write_email
from jess.commands.people.views import Channel, get_person
from jess.commands.runs.parking import carry_sources
from jess.db.connection_models import Connection
from jess.db.database import data_root
from jess.db.mail_models import EmailRow, MailDraftRow
from jess.db.people_models import ContactAddress
from jess.outside.sources import Whose, declare
from jess.providers.mail import Address
from jess.providers.problems import ProviderError
from jess.tools.effects import EffectResult
from jess.tools.questions import AskedCard
from jess.tools.registry import CHAT_ONLY, Call, Result, tool
from shared.sign_in_contract import Permission

_FOUND, _MOST_TO = 5, 6
_Word = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
_Say = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
# An address the user gave, or the id of a person they know
type Someone = UUID | Address
type Several = Annotated[list[Someone], Field(max_length=_MOST_TO)]


class EmailsWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Of the sender, the address or the subject. Null: the newest
    words: _Word | None = None


class EmailFound(BaseModel):
    email_id: UUID
    at: datetime
    sender: str
    subject: str
    # The user wrote it
    sent: bool
    untrusted: bool
    thread: ThreadRef = Field(exclude=True)


class DraftFound(BaseModel):
    """A draft that waits for the user, as it is in Gmail."""

    draft_id: UUID
    to: list[str]
    subject: str
    text: str
    untrusted: bool = True


class MailFound(BaseModel):
    emails: list[EmailFound]
    drafts: list[DraftFound]


class EmailWanted(BaseModel):
    """What isn't given stays as it is, or is found from the email it answers."""

    model_config = ConfigDict(extra="forbid")
    # What to say, or what to change, as the user asked
    say: _Say
    # The email it answers
    email_id: UUID | None = None
    # The draft to change
    draft_id: UUID | None = None
    to: Several | None = None
    cc: Several | None = None
    bcc: Several | None = None
    subject: _Word | None = None
    # Only when the user says so: everyone is answered by itself when the email was addressed to all of them
    reply_all: bool = False
    # By its code, only when the user asks for another than the email's
    language: Annotated[str, StringConstraints(pattern=r"^[a-z]{2}$")] | None = None
    # Files Jess keeps, as the user names them
    files: Annotated[list[_Word], Field(max_length=3)] | None = None
    # What a new email is about: it is sent from the account of its space
    item_id: UUID | None = None


class MessageWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Whom it is for; not needed to change one
    person_id: UUID | None = None
    # The card of the message to change
    decision_id: UUID | None = None
    say: _Say


declare(EmailFound, Whose.ROW)
declare(DraftFound, Whose.ROW)
declare(MailFound, Whose.YOURS)
declare(ThreadRef, Whose.YOURS, "thread_id")


@tool(
    "mail_find",
    "Find emails by a word of their sender or subject, the newest first, and the drafts you wrote that wait for the"
    " user. It gives who wrote and the subject, not the text.",
    EmailsWanted,
    answers=MailFound,
    given_to=CHAT_ONLY,
)
async def find(call: Call, wanted: EmailsWanted) -> Result:
    async with call.transaction() as session:
        query = select(EmailRow)
        if wanted.words is not None:
            columns = EmailRow.subject, EmailRow.sender_name, EmailRow.sender, cast(EmailRow.to_addresses, String)
            query = query.where(or_(*(each.icontains(wanted.words, autoescape=True) for each in columns)))
        rows = (await session.execute(query.order_by(EmailRow.at.desc()).limit(_FOUND))).scalars().all()
        drafts = []
        for row in (await left_open(session))[:_FOUND]:
            if (draft := _found(row)) is not None and row.run_id is not None:
                drafts.append(draft)
                # Its text may say what the run that wrote it had read
                await carry_sources(session, row.run_id, call.held.id)
    emails = [
        EmailFound(
            email_id=row.id,
            at=row.at,
            sender=f"{row.sender_name} ({row.sender})" if row.sender_name else row.sender or "",
            subject=row.subject,
            sent=row.sent,
            untrusted=row.untrusted,
            thread=ThreadRef(connection_id=row.connection_id, thread_id=row.thread_id),
        )
        for row in rows
    ]
    return Result(f"Found {len(emails)} emails", MailFound(emails=emails, drafts=drafts))


def _found(row: MailDraftRow) -> DraftFound | None:
    if row.shown is None or row.state != "open":
        return None
    told = EmailTold.model_validate(row.shown)
    return DraftFound(draft_id=row.id, to=list(told.to), subject=told.subject, text=told.text)


@tool(
    "mail_write",
    "Write an email in the user's name, when they ask: a reply (`email_id`), a new one (`to`), or a change to a draft"
    " (`draft_id`). It is a draft in Gmail and on a card. Give what to say in `say`, never the finished text: it is"
    " written the way the user writes. It is sent only by the user's rule or their yes, and the answer says which.",
    EmailWanted,
    answers=EffectResult,
    given_to=CHAT_ONLY,
    commands=(RequestEffect, RaiseDecision),
)
async def write(call: Call, wanted: EmailWanted) -> Result:
    known: dict[str, str] = {}
    if wanted.files and call.held.of_agent is not None:
        # They are in no space
        words = "I can't add my files to an email in the chat of another agent"
        raise CantWriteError(words)
    async with call.transaction() as session:
        email = await session.get(EmailRow, wanted.email_id) if wanted.email_id else None
        draft = await _draft(session, wanted, email)
        if draft is not None and email is None and draft.email_id is not None:
            email = await session.get(EmailRow, draft.email_id)
        wish = Wish(
            connection_id=await _account(session, wanted, email, draft),
            say=wanted.say,
            email=email,
            draft=draft,
            to=await _addresses(session, wanted.to, known),
            cc=await _addresses(session, wanted.cc, known),
            bcc=await _addresses(session, wanted.bcc, known),
            subject=wanted.subject,
            reply_all=wanted.reply_all,
            language=wanted.language,
            files=None if wanted.files is None else held_files(data_root(session), wanted.files),
        )
    try:
        effect = await write_email(call.held, wish, known)
        assert effect is not None  # noqa: S101 - it was asked for
        acted = await offer(call.held, effect)
    except ProviderError as error:
        words = "The mailbox isn't answering now"
        raise CantWriteError(words) from error
    card = acted.card.id if acted.card else None
    content = EffectResult(state=acted.state, problem=acted.problem, decision_id=card)
    return Result(f"Wrote an email: {acted.title}", content, card)


async def _draft(session: AsyncSession, wanted: EmailWanted, email: EmailRow | None) -> MailDraftRow | None:
    if wanted.email_id is not None and email is None:
        words = "There is no such email"
        raise CantWriteError(words)
    if wanted.draft_id is None:
        return None if email is None else await open_in(session, email.connection_id, email.thread_id)
    row = await draft_row(session, wanted.draft_id)
    if row is None or row.state != "open":
        words = "There is no such draft: it was sent or deleted"
        raise CantWriteError(words)
    return row


async def _addresses(
    session: AsyncSession, people: list[Someone] | None, known: dict[str, str]
) -> tuple[str, ...] | None:
    """Of a person, the first address the user confirmed. `known`: takes their name."""
    if people is None:
        return None
    found = []
    for each in people:
        if not isinstance(each, UUID):
            found.append(each.lower())
            continue
        person = await get_person(session, each)
        address = ContactAddress
        query = select(address.address).where(
            address.person_id == each, address.channel == Channel.EMAIL, address.claimed_by.is_(None)
        )
        first = (await session.execute(query.order_by(address.id).limit(1))).scalar_one_or_none()
        if first is None:
            words = "This person has no email address the user confirmed"
            raise CantWriteError(words)
        found.append(first.lower())
        known[first.lower()] = person.name
    return tuple(dict.fromkeys(found))


async def _account(
    session: AsyncSession, wanted: EmailWanted, email: EmailRow | None, draft: MailDraftRow | None
) -> UUID:
    """The one the thread or the draft is in; for a new email, the one of the item's space, or the only one."""
    if (there := draft or email) is not None:
        return there.connection_id
    writes = Connection.mail & Connection.granted.contains([Permission.MAIL_DRAFTS.value])
    query = select(Connection.id, Connection.space_id).where(writes).order_by(Connection.id)
    accounts = (await session.execute(query)).all()
    if wanted.item_id is not None:
        space_id = (await get_item(session, wanted.item_id)).space_id
        accounts = [each for each in accounts if each.space_id == space_id]
    if len(accounts) != 1:
        none, several = (
            "No account can write emails for this",
            "Several accounts could write it: say which item it is about",
        )
        raise CantWriteError(several if accounts else none)
    return accounts[0].id


@tool(
    "message_hand_off",
    "Write a message for someone the user reaches on WhatsApp or by text, which you can't send. A card shows it with a"
    " link that opens WhatsApp with the text, and the user sends it. Give `person_id`, or `decision_id` to change one, and what to say in `say`, not the"
    " finished text.",
    MessageWanted,
    answers=AskedCard,
    given_to=CHAT_ONLY,
    commands=(RaiseDecision,),
)
async def hand_over(call: Call, wanted: MessageWanted) -> Result:
    person_id = wanted.person_id
    if wanted.decision_id is not None:
        async with call.transaction() as session:
            person_id = (await handed_over(session, wanted.decision_id))[1].person_id
    if person_id is None:
        words = "Say whom it is for"
        raise CantWriteError(words)
    card = await hand_off(call.held, person_id, wanted.say, wanted.decision_id)
    return Result("Wrote a message to send", AskedCard(decision_id=card.id), card.id)
