"""
`/api/chats`: chats, what you write in them, and what you take back (features §9b, §18b; tech §1.16).

A write answers at once with the turn's run (`run_id`), whose words come by `GET /api/runs/{run_id}/events`. No route
here is logged: what you write is yours, and may hold a key.
"""

from http import HTTPStatus
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.chat.sending import (
    ChangeChat,
    NewChat,
    Sent,
    Words,
    change_chat,
    create_chat,
    delete_chat,
    remove_message,
    send,
)
from jess.chat.store import lock_chat, turn_at_work
from jess.chat.turns import Turns
from jess.chat.views import ChatPage, ChatView, read_chat, read_chats
from jess.commands.runs.stopping import stop_run

router = APIRouter(prefix="/chats", tags=["chats"])
_MISSING: dict[int | str, dict[str, Any]] = {HTTPStatus.NOT_FOUND: {"description": "No such chat, item or message"}}
_HELD: dict[int | str, dict[str, Any]] = {
    **_MISSING,
    HTTPStatus.CONFLICT: {
        "description": "`might_be_a_key`: it looks random, at `places`. Nothing was kept: send it with `send_anyway`"
    },
}


class NewMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Words
    send_anyway: bool = False


@router.get("")
@unlogged
async def get_chats(
    session: Session, offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 30
) -> ChatPage:
    return await read_chats(session, offset=offset, limit=limit)


@router.post("", responses=_HELD)
@unlogged
async def new_chat(request: Request, session: Session, body: NewChat) -> Sent:
    """Open a chat, on items or on a setup guide, and say the first thing in it, if there is one."""
    turns: Turns = request.app.state.turns
    sent = await create_chat(session, body)
    await turns.start_after(session, sent.run_id)
    return sent


@router.get("/{chat_id}", responses=_MISSING)
@unlogged
async def get_chat(session: Session, chat_id: UUID) -> ChatView:
    return await read_chat(session, chat_id)


@router.patch("/{chat_id}", responses=_MISSING)
@unlogged
async def patch_chat(session: Session, chat_id: UUID, body: ChangeChat) -> ChatView:
    """Another model, or the step of the guide you are at, from the next turn on."""
    await change_chat(session, chat_id, body)
    return await read_chat(session, chat_id)


@router.delete("/{chat_id}", responses=_MISSING)
@unlogged
async def remove_chat(request: Request, session: Session, chat_id: UUID) -> None:
    """Its messages go, and its turn stops. What it changed and cost stays."""
    turns: Turns = request.app.state.turns
    await lock_chat(session, chat_id)
    if (run_id := await turn_at_work(session, chat_id)) is not None:
        await stop_run(session, request.app.state.secrets, run_id)
        turns.stop_after(session, run_id)
    await delete_chat(session, chat_id)


@router.post("/{chat_id}/messages", responses=_HELD)
@unlogged
async def send_message(request: Request, session: Session, chat_id: UUID, body: NewMessage) -> Sent:
    """While a turn is at work, it reads this at its next step (`waits`), or the next turn does (D102)."""
    turns: Turns = request.app.state.turns
    sent = await send(session, chat_id, body.text, send_anyway=body.send_anyway)
    if sent.waits and sent.run_id is not None:
        # It may be waiting for an answer, which this takes the place of
        turns.wake_after(session, sent.run_id)
    else:
        await turns.start_after(session, sent.run_id)
    return sent


@router.delete(
    "/{chat_id}/messages/{message_id}",
    responses={**_MISSING, HTTPStatus.CONFLICT: {"description": "`already_read`: a turn read it"}},
)
@unlogged
async def take_back(session: Session, chat_id: UUID, message_id: UUID) -> None:
    await remove_message(session, chat_id, message_id)
