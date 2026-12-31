"""
`/api/decisions`: the Inbox's open cards, one card, the chat about it, and answering or dismissing it (features §9b, tech §1.16).

Each answer is its own POST, with the card's version and an idempotency key. A card that changed, expired or was
closed since refuses it with 409 `stale_decision`, the `reason` and the `current` card. Undo is the change set's
(`POST /api/activity/{change_set_id}/undo`): it undoes what the answer did and reopens the card.
"""

from dataclasses import replace
from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.written import Written
from jess.chat.cards import open_about
from jess.chat.in_the_way import open_in_the_way
from jess.chat.turns import Turns
from jess.commands import Actor, execute
from jess.commands.decisions.answering import DismissDecision, Version, answer_card
from jess.commands.decisions.inbox import read_inbox_beside
from jess.commands.decisions.templates import Answer
from jess.commands.decisions.views import Answered, DecisionView, Inbox, read_decision
from jess.commands.secrets.client import SecretsClient

router = APIRouter(prefix="/decisions", tags=["decisions"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such decision"},
    HTTPStatus.CONFLICT: {
        "description": "Refused: `stale_decision` with its `reason` and the `current` card, or `standing_decision`"
    },
    HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "The answer doesn't fit the card"},
}


class AnswerIn(BaseModel):
    # The version of the card answered
    version: Version
    answer: Answer


class DismissIn(BaseModel):
    version: Version


class ChatAbout(BaseModel):
    chat_id: UUID


@router.get("")
async def get_inbox(session: Session) -> Inbox:
    """The open cards, each with what the Inbox shows beside it (`beside`), for the kinds that have one."""
    return await read_inbox_beside(session)


@router.get("/{decision_id}", responses={HTTPStatus.NOT_FOUND: {"description": "No such decision"}})
async def get_decision(session: Session, decision_id: UUID) -> DecisionView:
    return await read_decision(session, decision_id)


@router.post("/{decision_id}/chat", responses=_REFUSED)
async def talk_about(session: Session, decision_id: UUID) -> ChatAbout:
    """The chat about this card, opened the first time. No model is called, and the card stays open."""
    return ChatAbout(chat_id=await open_about(session, decision_id))


@router.post("/{decision_id}/answer", responses=_REFUSED)
@unlogged
async def answer_decision(request: Request, session: Session, decision_id: UUID, body: AnswerIn) -> Written[Answered]:
    """An answer about the plan writes in your calendar too: 409 `calendar_unread` or `calendar_write_failed`."""
    client: SecretsClient = request.app.state.secrets
    done = await answer_card(session, client, decision_id, body.version, body.answer)
    turns: Turns = request.app.state.turns
    await turns.card_closed(session, decision_id)
    if (opened := await open_in_the_way(session, decision_id)) is not None:
        await turns.start_after(session, opened.run_id)
        done = replace(done, value=done.value.model_copy(update={"chat_id": opened.chat_id}))
    return Written.of(done)


@router.post("/{decision_id}/dismiss", responses=_REFUSED)
async def dismiss_decision(
    request: Request, session: Session, decision_id: UUID, body: DismissIn
) -> Written[DecisionView]:
    done = await execute(session, DismissDecision(decision_id=decision_id, version=body.version), actor=Actor.YOU)
    turns: Turns = request.app.state.turns
    await turns.card_closed(session, decision_id)
    return Written.of(done)
