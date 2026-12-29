"""A message on the send list, for the commands' examples (`Command.example`)."""

from uuid import UUID, uuid7

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.message import MessageShown
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ConfirmPayload
from jess.commands.layer import Actor, execute
from jess.commands.mail_replies.hand_off import KIND, HandedOver


async def example_message(session: AsyncSession, person: str = "Ada") -> UUID:
    """Its card."""
    message = MessageShown(text="Shall we meet at noon?", link=None, person=person)
    about = HandedOver(message=message, person_id=uuid7(), run_id=uuid7(), chat_id=None).model_dump(mode="json")
    payload = ConfirmPayload(title=f"Your message to {person}", yes_label="I sent it", no_label="Not needed")
    raised = RaiseDecision(kind=KIND.name, matter_key=f"{KIND.name}:{uuid7()}", payload=payload, about=about)
    card = (await execute(session, raised, actor=Actor.JESS)).value
    assert card is not None  # noqa: S101 - a new matter is always raised
    return card.id
