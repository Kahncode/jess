"""
What you asked to connect, and what came of it (tech §5.2): looked for, found or not, proposed on a card, connected.

A card is raised once for what it proposes. Closed, it comes back only when you ask again in a chat (features §18b).
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.incidents import CloseConnectionCards
from jess.commands.decisions.beside import Beside
from jess.commands.decisions.found import FoundBeside
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionState, DecisionView, read_decision
from jess.commands.layer import Actor, Command, CommandError, NotFoundError, execute
from jess.commands.mcp.finding.found import Found
from jess.db.mcp_models import FoundRow
from jess.db.models import Decision
from jess.db.time_models import Run
from jess.db.user import require_user

KIND = "mcp.found"
# "See it" opens what was found, where you say yes: no answer of the card connects anything
SEE, LATER = "see", "later"
_STOPPED = "I was stopped before I had found it. Ask me again"


class FoundState(StrEnum):
    LOOKING = "looking"
    FOUND = "found"
    NOTHING = "nothing"
    CONNECTED = "connected"


class FoundView(BaseModel):
    id: UUID
    # As it was asked for
    asked: str
    state: FoundState
    # Why there is nothing
    why: str | None
    # What a card shows. Its name and why are the words of a page
    found: Found | None
    # Of what it was found for, to begin with
    space_id: UUID | None
    chat_id: UUID | None
    # The connection it became. In a configuration you pasted it is there from the start, to finish
    server_id: UUID | None
    # Its card, answered or not. None: it was found in Settings
    card: DecisionView | None
    created_at: datetime


class FoundNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("I didn't find that, or it is no longer kept")


class NotFoundYetError(CommandError):
    code = "nothing_found"

    def __init__(self) -> None:
        super().__init__("There is nothing to connect: nothing was found, or it is connected already")


class ProposedBeforeError(CommandError):
    code = "proposed_before"

    def __init__(self) -> None:
        super().__init__("The user was shown this one before and didn't take it: go on without it")


async def add_found(session: AsyncSession, asked: str, **values: Any) -> UUID:  # noqa: ANN401 - the row's columns
    found_id = uuid.uuid7()
    new = {"id": found_id, "user_id": await require_user(session), "asked": asked, "state": FoundState.LOOKING.value}
    await session.execute(insert(FoundRow).values(**new | values))
    return found_id


async def change_found(session: AsyncSession, found_id: UUID, **values: Any) -> None:  # noqa: ANN401
    await session.execute(update(FoundRow).where(FoundRow.id == found_id).values(**values))


async def read_found_row(session: AsyncSession, found_id: UUID, *, lock: bool = False) -> FoundRow:
    query = select(FoundRow).where(FoundRow.id == found_id).execution_options(populate_existing=True)
    row = (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if row is None:
        raise FoundNotFoundError
    return row


async def read_found(session: AsyncSession, found_id: UUID) -> FoundView:
    """What came of it. One whose run was stopped, or lost, found nothing: that end writes no row of its own here."""
    # One statement: a run that ends meanwhile is never seen without what it found
    query = select(FoundRow, Run.status).outerjoin(Run, Run.id == FoundRow.run_id).where(FoundRow.id == found_id)
    read = (await session.execute(query.execution_options(populate_existing=True))).one_or_none()
    if read is None:
        raise FoundNotFoundError
    row, run_status = read
    view = await _view(session, row)
    if view.state == FoundState.LOOKING and run_status != "running":
        return view.model_copy(update={"state": FoundState.NOTHING, "why": _STOPPED})
    return view


async def found_in_chat(session: AsyncSession, chat_id: UUID) -> list[FoundView]:
    """Those a card of the chat shows, the oldest first: the last one for each card."""
    query = select(FoundRow).where(FoundRow.chat_id == chat_id, FoundRow.decision_id.is_not(None))
    rows = (await session.execute(query.order_by(FoundRow.id).execution_options(populate_existing=True))).scalars()
    by_card = {row.decision_id: row for row in rows}
    return [await _view(session, each) for each in by_card.values()]


async def waits_in_chat(session: AsyncSession, chat_id: UUID) -> bool:
    waiting = select(FoundRow.id).join(Decision, Decision.id == FoundRow.decision_id)
    waiting = waiting.where(FoundRow.chat_id == chat_id, Decision.state == DecisionState.OPEN).limit(1)
    return (await session.execute(waiting)).first() is not None


async def _view(session: AsyncSession, row: FoundRow) -> FoundView:
    given = {name: getattr(row, name) for name in FoundView.model_fields if name != "card"}
    card = None if row.decision_id is None else await read_decision(session, row.decision_id)
    return FoundView.model_validate(given | {"card": card})


class ProposedConnection(DecisionKind):
    name = KIND
    template = Template.CHOOSE
    undated = "A suggestion: nothing is connected until you say so"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:  # noqa: ARG002
        if isinstance(answer, ChooseAnswer) and answer.option == LATER:
            return "I won't bring it up again. Ask me when you want it."
        return "Nothing is connected until you say so there."

    async def beside(self, session: AsyncSession, card: DecisionView) -> Beside | None:
        query = select(FoundRow).where(FoundRow.decision_id == card.id).order_by(FoundRow.id.desc()).limit(1)
        row = (await session.execute(query)).scalar_one_or_none()
        return None if row is None else FoundBeside(found_id=row.id, chat_id=row.chat_id)


register_kind(ProposedConnection())


def matter_of_server(server_id: UUID) -> str:
    """The card of one you pasted, which is a connection already: two accounts of one service are two."""
    return f"{KIND}:server:{server_id}"


async def propose_found(
    session: AsyncSession, found_id: UUID, *, again: bool, chat_id: UUID | None = None, item_id: UUID | None = None
) -> DecisionView:
    """
    Its card. `again`: you asked for it now, so also when you closed one before. ProposedBeforeError otherwise.
    """
    row = await read_found_row(session, found_id, lock=True)
    if row.found is None or row.state != FoundState.FOUND:
        raise NotFoundYetError
    found = Found.model_validate(row.found)
    payload = ChoosePayload(
        title=f"Connect {found.name}?",
        line="Nothing is connected until you say so.",
        options=[Option(key=SEE, label="See what I found"), Option(key=LATER, label="Not now")],
    )
    matter = matter_of_server(row.server_id) if row.server_id else f"{KIND}:{found.matter()}"
    card = RaiseDecision(kind=KIND, matter_key=matter, payload=payload, item_id=item_id, again=again)
    raised = (await execute(session, card, actor=Actor.JESS)).value
    if raised is None:
        raise ProposedBeforeError
    # One proposed before under the same card gives it its place
    await change_found(session, found_id, chat_id=chat_id, decision_id=raised.id)
    return raised


async def close_card(session: AsyncSession, row: FoundRow, why: str) -> None:
    if row.decision_id is not None:
        matter = (await read_decision(session, row.decision_id)).matter_key
        await execute(session, CloseConnectionCards(matters=(matter,), why=why), actor=Actor.JESS)
