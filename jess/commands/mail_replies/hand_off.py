"""
A message Jess can't send (features §14): its text on a card, with a link that opens WhatsApp with it filled in.

Nothing leaves from here: the link is yours to open, and the message yours to send. What the text may give away is said
as for an email, by the same checks, for the person it is for.
"""

import re
from datetime import date
from typing import Any, ClassVar
from urllib.parse import quote
from uuid import UUID, uuid7

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.decisions.asked import asked_in
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.message import MessageBeside, MessageShown
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ConfirmPayload, Fact, Template
from jess.commands.decisions.views import DecisionState, DecisionView, database_now
from jess.commands.effects.actions import OWN, Declared, Doing, Effect, TargetState
from jess.commands.effects.checking import answers_to, questions_of, said_of
from jess.commands.effects.deciding import Wanted, asker_of
from jess.commands.layer import Actor, Command, NotFoundError, execute
from jess.commands.mail_replies.drafting import Message, drafter
from jess.commands.mail_replies.kept import carry_from
from jess.commands.mail_replies.knowing import what_jess_knows
from jess.commands.people.views import Channel, get_person
from jess.commands.runs.leases import HeldRun
from jess.commands.writing.drafting import how_to_write
from jess.commands.writing.recipient import Recipient
from jess.db.models import Decision, Space
from jess.db.people_models import ContactAddress
from jess.settings import get_settings
from shared.sign_in_contract import Provider

_TITLE = 120
_FEWEST_DIGITS = 8


class HandOff(Effect):
    """What the checks read of it. Never registered: nothing can ask for it, nor make it."""

    action = "messages.hand_off"
    provider: ClassVar[Provider | None] = None
    does = happened = did_not = yes_label = no_label = "hand over a message"
    space_id: UUID
    person_id: UUID
    words: str

    def declare(self, target: TargetState | None) -> Declared:  # noqa: ARG002
        return Declared(
            connection=OWN,
            space_id=self.space_id,
            target=f"person:{self.person_id}",
            text=self.words,
            person_id=self.person_id,
            reaches_others=True,
            undoable=False,
        )

    def title(self) -> str:
        return "Hand over a message"

    def facts(self, target: TargetState | None) -> list[Fact]:  # noqa: ARG002
        return []

    def for_checker(self, target: TargetState | None) -> list[Fact]:  # noqa: ARG002
        return []

    async def perform(self, doing: Doing) -> None:
        raise NotImplementedError


class HandedOver(BaseModel, frozen=True):
    """What its card keeps: the message, whom it is for, and the run and chat that wrote it."""

    message: MessageShown
    person_id: UUID
    run_id: UUID
    chat_id: UUID | None


class NoSuchMessageError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("There is no such message: its card was answered")


async def handed_over(session: AsyncSession, decision_id: UUID) -> tuple[Decision, HandedOver]:
    """The message on this open card, to change it."""
    card = await session.get(Decision, decision_id)
    if card is None or card.kind != KIND.name or card.state != DecisionState.OPEN:
        raise NoSuchMessageError
    return card, HandedOver.model_validate(card.about)


class HandOffKind(DecisionKind):
    name = HandOff.action
    template = Template.CONFIRM
    stays = True
    undated = "The reply is yours to send, at your own time"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None

    async def beside(self, session: AsyncSession, card: DecisionView) -> MessageBeside | None:
        kept = HandedOver.model_validate((await session.get_one(Decision, card.id)).about)
        return MessageBeside(message=kept.message, asked=await asked_in(session, kept.run_id, kept.chat_id))


KIND = register_kind(HandOffKind())


def told(today: date, knows: str, now_says: str | None, say: str) -> str:
    """What the writer is given. `now_says`: the message to change."""
    parts = (
        f"Today is {today:%A %Y-%m-%d}.",
        f"What is known:\n{knows}" if knows else "",
        f"The message as it is:\n{now_says}" if now_says else "",
        f"What the user wants said:\n{say}",
    )
    return "\n\n".join(filter(None, parts))


async def hand_off(held: HeldRun, person_id: UUID, say: str, changes: UUID | None = None) -> DecisionView:
    """Write it, and raise its card. `changes`: the open card of the message to write again, which says it from then on."""
    from jess.agents.prompts import prompt  # noqa: PLC0415 - the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415

    async with held.record.transaction() as session:
        matter, now_says = f"{KIND.name}:{uuid7()}", None
        if changes is not None:
            card, kept = await handed_over(session, changes)
            matter, now_says = card.matter_key, kept.message.text
            await carry_from(session, kept.run_id, held)
        person = await get_person(session, person_id)
        number = await _number(session, person_id)
        # A person is in no space: what the text costs, and is asked about, is the first one's
        space_id = (await session.execute(select(Space.id).order_by(Space.id).limit(1))).scalar_one()
        name, today = await assistant_name(session, get_settings().data.root), await database_now(session)
    how = await how_to_write(held, Recipient(Channel.WHATSAPP, address=number, person_id=person_id), answers=False)
    knows = await what_jess_knows(held, (), None, person_id)
    instructions = f"{prompt('write-message', name)}\n\n{how.instructions}"
    said = await structured(await drafter(held, None), instructions, told(today, knows, now_says, say), Message)
    warnings = await _warnings(held, HandOff(space_id=space_id, person_id=person_id, words=said.text))
    link = f"https://wa.me/{number.lstrip('+')}?text={quote(said.text, safe='')}" if number else None
    payload = ConfirmPayload(
        title=f"Your message to {person.name}"[:_TITLE],
        line="\n\n".join(warnings) or None,
        yes_label="I sent it",
        no_label="Not needed",
    )
    message = MessageShown(text=said.text, link=link, person=person.name)
    async with held.work(frozenset({RaiseDecision.command})).transaction() as session:
        asker = await asker_of(session)
        about = HandedOver(message=message, person_id=person_id, run_id=held.id, chat_id=asker.chat_id)
        kept_with = about.model_dump(mode="json")
        raised = RaiseDecision(kind=KIND.name, matter_key=matter, payload=payload, about=kept_with, again=True)
        card = (await execute(session, raised, actor=Actor.JESS)).value
    assert card is not None  # noqa: S101 - a new matter is always raised
    return card


async def _warnings(held: HeldRun, effect: HandOff) -> tuple[str, ...]:
    async with held.work().transaction() as session:
        wanted = Wanted.by(await asker_of(session), effect, None)
        questions = await questions_of(session, wanted)
    answers = await answers_to(held.record, held.client, questions)
    async with held.record.transaction() as session:
        return (await said_of(session, wanted, answers)).warnings


async def _number(session: AsyncSession, person_id: UUID) -> str | None:
    """In the international form WhatsApp takes. None: there is none you confirmed, or it can't be told."""
    query = select(ContactAddress.channel, ContactAddress.address).where(
        ContactAddress.person_id == person_id,
        ContactAddress.channel.in_([Channel.WHATSAPP, Channel.PHONE]),
        ContactAddress.claimed_by.is_(None),
    )
    rows = (await session.execute(query.order_by(ContactAddress.id))).all()
    for _, address in sorted(rows, key=lambda row: row.channel != Channel.WHATSAPP):
        number = re.sub(r"[^\d+]", "", re.sub(r"^\s*00", "+", address))
        if re.fullmatch(rf"\+\d{{{_FEWEST_DIGITS},15}}", number):
            return number
    return None
