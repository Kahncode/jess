"""
A message Jess can't send (features §14): its text on a card, with a link that opens WhatsApp with it filled in.

Nothing leaves from here: the link is yours to open, and the message yours to send. What the text may give away is said
as for an email, by the same checks, for the person it is for.
"""

import re
from typing import Any, ClassVar
from urllib.parse import quote
from uuid import UUID, uuid7

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.decisions.beside import MessageBeside
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.message import MessageShown
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ConfirmPayload, Fact, Template
from jess.commands.decisions.views import DecisionView, database_now
from jess.commands.effects.actions import OWN, Declared, Doing, Effect, TargetState
from jess.commands.effects.checking import answers_to, questions_of, said_of
from jess.commands.effects.deciding import Wanted, asker_of
from jess.commands.layer import Actor, Command, execute
from jess.commands.mail_replies.drafting import Message, drafter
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


class HandOffKind(DecisionKind):
    name = HandOff.action
    template = Template.CONFIRM
    stays = True

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None

    async def beside(self, session: AsyncSession, card: DecisionView) -> MessageBeside | None:
        about = (await session.get_one(Decision, card.id)).about
        return None if about is None else MessageBeside(message=MessageShown.model_validate(about))


KIND = register_kind(HandOffKind())


async def hand_off(held: HeldRun, person_id: UUID, say: str) -> DecisionView:
    """Write it, and raise its card."""
    from jess.agents.prompts import prompt  # noqa: PLC0415 - the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415

    async with held.record.transaction() as session:
        person = await get_person(session, person_id)
        number = await _number(session, person_id)
        # A person is in no space: what the text costs, and is asked about, is the first one's
        space_id = (await session.execute(select(Space.id).order_by(Space.id).limit(1))).scalar_one()
        name, today = await assistant_name(session, get_settings().data.root), await database_now(session)
    how = await how_to_write(held, Recipient(Channel.WHATSAPP, address=number, person_id=person_id), answers=False)
    knows = await what_jess_knows(held, (), None, person_id)
    told = [f"Today is {today:%A %Y-%m-%d}.", f"What is known:\n{knows}" if knows else ""]
    told.append(f"What the user wants said:\n{say}")
    instructions = f"{prompt('write-message', name)}\n\n{how.instructions}"
    said = await structured(await drafter(held, None), instructions, "\n\n".join(filter(None, told)), Message)
    warnings = await _warnings(held, HandOff(space_id=space_id, person_id=person_id, words=said.text))
    link = f"https://wa.me/{number.lstrip('+')}?text={quote(said.text, safe='')}" if number else None
    payload = ConfirmPayload(
        title=f"Message for {person.name}"[:_TITLE],
        line="\n\n".join(warnings) or None,
        yes_label="I sent it",
        no_label="Leave it",
    )
    about = MessageShown(text=said.text, link=link).model_dump(mode="json")
    raised = RaiseDecision(kind=KIND.name, matter_key=f"{KIND.name}:{uuid7()}", payload=payload, about=about)
    async with held.work(frozenset({RaiseDecision.command})).transaction() as session:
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
