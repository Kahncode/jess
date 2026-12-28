"""
When an account that worked can't be read any more (features §18b): one card in the Inbox, until it works again.

An incident starts when the account breaks (`connections.broken_since`) and ends with the first read that works: every
read calls `follow_health`, which raises the card once and closes it. It asks nothing, so no answer closes it.
"""

from typing import Any, Self
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.views import read_row
from jess.commands.decisions.beside import Beside
from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionState, DecisionView, database_now
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.runs.cards import when
from jess.commands.secrets.accounts import account_beside
from jess.commands.secrets.expiring import MATTER as EXPIRING
from jess.db.connection_models import Connection
from jess.db.models import Decision
from jess.db.notification_models import NotificationKind
from jess.db.secret_models import SecretRow
from shared.sign_in_contract import Provider, connection_name

ENDED = "connections.ended"
_LINE = "I've stopped planning. Nothing is lost: once I can read them again, I carry on from there."


class ConnectionEnded(DecisionKind):
    """Reconnect or Open Connections: the app opens them, and neither is an answer."""

    name = ENDED
    template = Template.CHOOSE
    standing = True
    by_time = True
    notifies = NotificationKind.FAILURE

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None

    def depends_on(self, matter_key: str) -> str | None:
        return f"connection:{matter_key.removeprefix(f'{ENDED}:')}"

    async def beside(self, session: AsyncSession, card: DecisionView) -> Beside | None:
        return await account_beside(session, UUID(card.matter_key.removeprefix(f"{ENDED}:")))


register_kind(ConnectionEnded())


class CloseConnectionCards(Command[int]):
    """Close the cards about an account: it works again, or it was removed. Its value: how many."""

    command = "connections.close_cards"
    matters: tuple[str, ...]
    why: str

    async def apply(self, session: AsyncSession) -> Done[int]:
        query = select(Decision).where(Decision.matter_key.in_(self.matters), Decision.state == DecisionState.OPEN)
        rows = list((await session.execute(query.with_for_update())).scalars())
        for row in rows:
            await close(session, row, DecisionState.DISMISSED, None)
        return Done(self.why, len(rows))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        matter = f"{ENDED}:{UUID(int=1)}"
        card = _card(matter, "", "I can't read your work calendars", _LINE)
        dated = card.model_copy(update={"decide_by": await database_now(session)})
        await execute(session, dated, actor=Actor.JESS)
        return cls(matters=(matter,), why="It works again")


async def follow_health(session: AsyncSession, connection_id: UUID) -> None:
    """Raise the account's card when it broke, close it once it works. However often it is called: one card."""
    row = await read_row(session, connection_id)
    matter = f"{ENDED}:{row.id}"
    if row.problem is None:
        await _close(session, (matter,), f"{row.name} works again")
        return
    if row.broken_since is None:
        return
    # Its sign-in's end was announced: that card is this one now
    name = connection_name(Provider(row.provider), row.id)
    secrets = (await session.execute(select(SecretRow.id).where(SecretRow.connection == name))).scalars()
    await _close(session, tuple(f"{EXPIRING}{each}" for each in secrets), f"{row.name} can't be read any more")
    line = f"Since {await when(session, row.broken_since)}. {_LINE}"
    card = _card(matter, row.broken_since.isoformat(), await _title(session, row), line)
    await execute(session, card.model_copy(update={"decide_by": row.broken_since}), actor=Actor.JESS)


async def close_cards(session: AsyncSession, connection_id: UUID, name: str) -> None:
    """The account was removed: nothing is left to reconnect."""
    await _close(session, (f"{ENDED}:{connection_id}",), f"{name} was removed")


async def _close(session: AsyncSession, matters: tuple[str, ...], why: str) -> None:
    await execute(session, CloseConnectionCards(matters=matters, why=why), actor=Actor.JESS)


async def _title(session: AsyncSession, row: Connection) -> str:
    """By whose calendars they are; by the address when you have two accounts of the kind."""
    same = select(Connection.id).where(Connection.kind == row.kind, Connection.id != row.id).limit(1)
    if (await session.execute(same)).first() is None:
        return f"I can't read your {row.kind} calendars"
    return f"I can't read the calendars of {row.name}"[:120]


def _card(matter: str, material: str, title: str, line: str) -> RaiseDecision:
    options = [Option(key="reconnect", label="Reconnect"), Option(key="open", label="Open Connections")]
    payload = ChoosePayload(title=title, line=line, options=options)
    return RaiseDecision(kind=ENDED, matter_key=matter, material=material, payload=payload)
