"""What Jess may do in an account's mailbox (D141): your choice, before the first sign-in or any time after."""

from typing import Self
from uuid import UUID

from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.commands import AddConnection
from jess.commands.connections.views import mail_choice, read_row
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.mail.opening import wait_for_look_back, wait_for_mail
from jess.commands.onboarding.progress import MarkState, mark
from jess.db.connection_models import Connection
from jess.db.contact_models import PeopleLookback
from jess.db.mail_models import Mailbox
from shared.sign_in_contract import MailChoice

# The card that asks an account connected before mail was there (web/src/routes/setup/steps.ts)
MAIL_CARD = "feature:mail"


class ChooseMail(Command[None]):
    """
    What is turned on works once you signed in for it; what is turned off stops at once.

    Turned off, mail is no longer read. What was found stays; turned on again, it starts as a new mailbox does, and how
    far back to look for people is asked again.
    """

    command = "connections.choose_mail"
    connection_id: UUID
    choice: MailChoice

    async def apply(self, session: AsyncSession) -> Done[None]:
        if not self.choice.on:
            # A read under way would write its emails and its place back. Before the connection's lock, which it may need
            await wait_for_mail(session, self.connection_id)
            await wait_for_look_back(session, self.connection_id)
        connection = await read_row(session, self.connection_id, lock=True)
        if mail_choice(connection) != self.choice:
            values: dict[str, bool | None] = {
                "mail": self.choice.on,
                "mail_send": self.choice.send,
                "mail_organize": self.choice.organize,
                "mail_auto_reply": self.choice.auto_reply,
            }
            if not self.choice.on:
                values["people_back"] = None
            await session.execute(update(Connection).where(Connection.id == connection.id).values(**values))
        if not self.choice.on:
            await session.execute(delete(Mailbox).where(Mailbox.connection_id == connection.id))
            await session.execute(delete(PeopleLookback).where(PeopleLookback.connection_id == connection.id))
        # You have seen the choice, whatever it is: the card has nothing left to ask
        await mark(session, MAIL_CARD, MarkState.MET, replace=False)
        return Done(f"{_said(self.choice)} for {connection.name}", None, space_id=connection.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        added = await execute(session, await AddConnection.example(session), actor=Actor.YOU)
        return cls(connection_id=added.value, choice=MailChoice(on=True, organize=True))


def _said(choice: MailChoice) -> str:
    if not choice.on:
        return "Turned mail off"
    parts = (
        (choice.send, "sending"),
        (choice.organize, "labelling and archiving"),
        (choice.auto_reply, "turning on automatic replies"),
    )
    more = [said for on, said in parts if on]
    return ", ".join(["Allowed reading mail", "writing drafts", *more])
