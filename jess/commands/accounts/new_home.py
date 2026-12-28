"""
Where the Jess calendar goes once the account that held it was removed (tech §5.1): one card in the Inbox.

It offers the accounts there are, or to wait for the one that left. It closes by itself when that one is back.
The old calendar stays the one Jess knows until the new one is made, so a move that failed is asked again.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Self
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.commands import KeepJessCalendar
from jess.commands.calendars.jess_calendar import YourAnswer, set_up_jess_calendar
from jess.commands.connections.commands import AddConnection
from jess.commands.connections.incidents import CloseConnectionCards
from jess.commands.connections.views import read_row
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.secrets.accounts import account_label
from jess.commands.secrets.client import SecretsClient
from jess.db.calendar_write_models import JessCalendarRow
from jess.db.connection_models import Connection
from jess.jobs import defer, job
from jess.settings import get_settings

NEW_HOME = "calendars.new_home"
WAIT = "wait"
# A card has four answers at most, and one is to wait
_MOST = 3


class MoveJessCalendar(Command[None]):
    """A new Jess calendar in this account, in the place of the old one once it is made."""

    command = "calendars.move_jess_calendar"
    connection_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await read_row(session, self.connection_id)
        await session.execute(update(JessCalendarRow).values(moving_to=row.id))
        await defer(session, make_jess_calendar, connection_id=str(row.id))
        return Done(f"Making the Jess calendar in {row.name}", None, space_id=row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        connection_id = (await execute(session, await AddConnection.example(session), actor=Actor.YOU)).value
        await execute(session, await KeepJessCalendar.example(session), actor=Actor.JESS)
        return cls(connection_id=connection_id)


class NewHome(DecisionKind):
    name = NEW_HOME
    template = Template.CHOOSE
    undated = "The plan goes on without a Jess calendar until you choose"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        if isinstance(answer, ChooseAnswer) and answer.option != WAIT:
            return MoveJessCalendar(connection_id=UUID(answer.option))
        return None

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:  # noqa: ARG002
        waits = isinstance(answer, ChooseAnswer) and answer.option == WAIT
        return "I'll use the old one again once its account is back." if waits else None


register_kind(NewHome())


async def ask_new_home(session: AsyncSession) -> bool:
    """Ask where, while the Jess calendar's account is gone and another could hold one. Whether a card is open."""
    kept = (await session.execute(select(JessCalendarRow.account_id))).scalar_one_or_none()
    query = select(Connection).where(Connection.account_id.is_not(None)).order_by(Connection.created_at, Connection.id)
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars().all()
    if kept is None or not rows or any(row.account_id == kept for row in rows):
        closed = CloseConnectionCards(matters=(NEW_HOME,), why="The Jess calendar has its account")
        await execute(session, closed, actor=Actor.JESS)
        return False
    return await _ask(session, rows[:_MOST], kept)


async def _ask(session: AsyncSession, rows: Sequence[Connection], material: str) -> bool:
    options = [Option(key=str(row.id), label=_name(row)) for row in rows]
    payload = ChoosePayload(
        title="Which account gets a new Jess calendar?",
        line="The account that had it was removed. The old one is still in Google, and I use it again if you connect "
        "that account later.",
        options=[*options, Option(key=WAIT, label="Wait for the old one")],
    )
    ids = ",".join(str(row.id)[-12:] for row in rows)
    card = RaiseDecision(kind=NEW_HOME, matter_key=NEW_HOME, material=f"{material}:{ids}"[-200:], payload=payload)
    return (await execute(session, card, actor=Actor.JESS)).value is not None


def _name(row: Connection) -> str:
    label = account_label(row.provider, row.kind)
    return label if row.name == label else f"{label}, {row.name}"[:200]


@job(name="calendars.make_jess_calendar")
async def make_jess_calendar(session: AsyncSession, connection_id: str) -> None:
    client = SecretsClient(get_settings().secrets)
    try:
        await move_in(session, client, UUID(connection_id))
    finally:
        await client.close()


async def move_in(session: AsyncSession, client: SecretsClient, connection_id: UUID) -> None:
    """Make it, or find one of this Jess's there. When the account can't be used, ask again."""
    moving_to = (await session.execute(select(JessCalendarRow.moving_to))).scalar_one_or_none()
    if moving_to != connection_id:
        return  # made already, or your answer was undone or changed
    query = select(Connection).where(Connection.account_id.is_not(None)).order_by(Connection.created_at, Connection.id)
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars().all()
    if all(row.id != connection_id for row in rows):
        return  # removed meanwhile, which asked again if it had to
    done = await set_up_jess_calendar(session, client, connection_id, YourAnswer(make_new=True), move=True)
    if done.state == "problem":
        await _ask(session, rows[:_MOST], f"failed {datetime.now(UTC).isoformat()}")
    else:
        # Closes the card, if another account connected meanwhile raised it again
        await ask_new_home(session)
