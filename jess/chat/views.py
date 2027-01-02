"""Chats as the app reads them: the list, and one with its messages and what each reply did ("Show work")."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.chat.cards import has_card_in_hand, read_cards
from jess.chat.changed import ChangedTask, needs_yes, not_undone, read_approvals, read_changed
from jess.chat.pictures import PictureRef, picture_refs
from jess.chat.runs_of import runs_behind
from jess.chat.sending import GuideContext
from jess.chat.started import PageFrom, Started, read_started
from jess.chat.store import ChatNotFoundError, turn_at_work
from jess.chat.together import TogetherView, read_together
from jess.chat.work_views import Made, WorkView, lasted, read_made, read_work
from jess.commands.brain.read import PageName, named
from jess.commands.costs.limits import Target
from jess.commands.decisions.views import DecisionView, read_decision
from jess.commands.items.common import ItemRef
from jess.commands.mcp.finding.rows import FoundView, found_in_chat, waits_in_chat
from jess.commands.runs.questions import open_question
from jess.commands.series import clock
from jess.db.agent_models import AgentKeyRow
from jess.db.chat_models import Chat, ChatItem, Message
from jess.db.item_models import Item
from jess.db.run_models import ToolCall
from jess.db.time_models import Run
from jess.outside.markers import unmarked
from jess.tools.code import code_of

_GIST_LENGTH = 120


class ToolUsed(BaseModel):
    tool: str
    status: Literal["running", "done", "refused", "failed"]
    # In a few words, or the code of what refused it
    said: str | None
    # The code it ran, and what that printed: maybe someone else's words
    code: str | None
    output: str | None


class ReplyWork(BaseModel):
    """What a reply took, behind "Show work"."""

    run_id: UUID
    # Those of the runs it started, too
    tools: list[ToolUsed]
    # In US dollars, with theirs
    cost: Decimal
    seconds: float | None
    # The address of the app the last of its tools opened for you, such as a list with its filter
    opens: str | None
    # It is what work handed over reports, not a turn's
    background: bool
    # When Jess prepared it, before this chat was opened at its task's time. None: it was said as it was made
    prepared_at: datetime | None
    # What undoes all it changed (`POST /api/activity/{id}/undo`); None: it changed nothing, or you undid it
    change_set_id: UUID | None


class EndReason(BaseModel):
    code: str
    words: str


class OverLimit(BaseModel):
    """You are over this limit: the turn was answered all the same (D99)."""

    target: Target
    amount: Decimal
    used: Decimal


class MessageView(BaseModel):
    id: UUID
    # `agent`: the one the chat is of, never you
    author: Literal["you", "agent", "jess"]
    # Of a reply, as it was when the turn ended: its dates, times and amounts are markers (tech §4.2)
    text: str
    created_at: datetime
    # Of yours: `GET /api/chats/{id}/pictures/{picture_id}`
    pictures: list[PictureRef]
    # Yours: no turn read it yet, so it can be removed
    waits: bool
    # Of a reply: how its turn ended, and why when it isn't an answer
    ended: Literal["answer", "stopped", "failed", "interrupted"] | None
    reason: EndReason | None
    over_limit: OverLimit | None
    work: ReplyWork | None
    # Of a reply: the pages of the web it is from, linked under it
    pages: list[PageFrom]


class ChatOf(BaseModel):
    """The agent of yours that writes in a chat, with its key."""

    key_id: UUID
    name: str
    # Its key is gone: it writes here no more
    removed: bool


class ChatView(BaseModel):
    id: UUID
    title: str
    # None: only you write in it
    agent: ChatOf | None
    # Its own; None: the one conversations use
    model: str | None
    guide: GuideContext | None
    # The page of the brain it is about
    page: PageName | None
    items: list[ItemRef]
    messages: list[MessageView]
    # What it handed over and hasn't reported yet, the oldest first
    work: list[WorkView]
    # It was opened for this task, which you do together. None: for none
    together: TogetherView | None
    # What the last of its work makes, or what Jess prepared for the task you do together
    made: Made | None
    # The turn at work: its stream is `GET /api/runs/{id}/events`
    replying: UUID | None
    question: DecisionView | None
    # Those of the Inbox it is about: the ones closed, then the one in hand, with what is beside it. Empty: about none
    cards: list[DecisionView]
    # What its turns asked your yes for, answered or not
    approvals: list[DecisionView]
    # What was found to connect, and shown in it
    connections: list[FoundView]
    # What its turns changed, less what you undid
    changed: list[ChangedTask]


class ChatListed(BaseModel):
    id: UUID
    title: str
    # The name of the agent of yours that writes in it
    agent: str | None
    state: (
        Literal["question", "replying", "needs_yes", "working", "reported_back", "stopped", "failed", "interrupted"]
        | None
    )
    # The start of the last message; while work goes on, where that is
    gist: str
    # The end of the time of the task you do together, while it lasts. None: it is for none, or not now
    together_until: datetime | None
    updated_at: datetime


class ChatPage(BaseModel):
    chats: list[ChatListed]
    # Where the next ones start, null on the last page
    next_offset: int | None


async def read_chats(session: AsyncSession, *, offset: int, limit: int) -> ChatPage:
    """The last written in first."""
    query = select(Chat).order_by(Chat.updated_at.desc(), Chat.id.desc()).offset(offset).limit(limit + 1)
    chats = (await session.execute(query)).scalars().all()
    listed = [await _listed(session, chat) for chat in chats[:limit]]
    return ChatPage(chats=listed, next_offset=offset + limit if len(chats) > limit else None)


async def _listed(session: AsyncSession, chat: Chat) -> ChatListed:
    last = select(Message.text, Message.ended, Run.works_for_id).outerjoin(Run, Run.id == Message.run_id)
    last = last.where(Message.chat_id == chat.id).order_by(Message.id.desc()).limit(1)
    gist, ended, reported = (await session.execute(last)).first() or ("", None, None)
    work = await read_work(session, chat.id)
    if await open_question(session, chat.id) is not None or any(each.question for each in work):
        state = "question"
    elif await turn_at_work(session, chat.id) is not None:
        state = "replying"
    elif await has_card_in_hand(session, chat.id):
        state = "question"
    elif await needs_yes(session, chat.id):
        state = "needs_yes"
    elif await waits_in_chat(session, chat.id):
        state = "question"
    elif work:
        state, gist = "working", work[-1].doing or work[-1].title
    elif ended == "answer":
        state = None if reported is None else "reported_back"
    else:
        state = ended
    return ChatListed.model_validate(
        {
            "id": chat.id,
            "title": chat.title,
            "agent": None if (agent := await _agent(session, chat)) is None else agent.name,
            "state": state,
            "gist": unmarked(gist)[:_GIST_LENGTH],
            "together_until": await _together_until(session, chat.id),
            "updated_at": chat.updated_at,
        }
    )


async def _together_until(session: AsyncSession, chat_id: UUID) -> datetime | None:
    at = await read_together(session, chat_id)
    return at.ends_at if at and at.starts_at and at.ends_at and at.starts_at <= clock.now() < at.ends_at else None


async def _agent(session: AsyncSession, chat: Chat) -> ChatOf | None:
    if chat.agent_key_id is None:
        return None
    key = (await session.execute(select(AgentKeyRow).where(AgentKeyRow.id == chat.agent_key_id))).scalar_one()
    return ChatOf(key_id=key.id, name=key.name, removed=key.removed_at is not None)


async def read_chat(session: AsyncSession, chat_id: UUID) -> ChatView:
    if (chat := (await session.execute(select(Chat).where(Chat.id == chat_id))).scalar_one_or_none()) is None:
        raise ChatNotFoundError
    items = select(Item.id, Item.title).join(ChatItem, ChatItem.item_id == Item.id).where(ChatItem.chat_id == chat_id)
    card = await open_question(session, chat_id)
    return ChatView(
        id=chat.id,
        title=chat.title,
        agent=await _agent(session, chat),
        model=chat.model,
        page=None if chat.page is None else named(chat.page),
        guide=None if chat.guide is None else GuideContext.model_validate(chat.guide),
        items=[ItemRef(id=i, title=title) for i, title in (await session.execute(items.order_by(ChatItem.id))).all()],
        messages=await _messages(session, chat_id),
        work=await read_work(session, chat_id),
        together=await read_together(session, chat_id),
        made=await read_made(session, chat_id),
        replying=await turn_at_work(session, chat_id),
        question=None if card is None else await read_decision(session, card),
        cards=await read_cards(session, chat_id),
        approvals=await read_approvals(session, chat_id),
        connections=await found_in_chat(session, chat_id),
        changed=await read_changed(session, chat_id),
    )


async def _messages(session: AsyncSession, chat_id: UUID) -> list[MessageView]:
    changed = not_undone().label("changed")
    query = select(Message, Run, changed).outerjoin(Run, Run.id == Message.run_id).where(Message.chat_id == chat_id)
    rows = (await session.execute(query.order_by(Message.id))).all()
    started = await read_started(session, chat_id)
    pictures = await picture_refs(session, chat_id)
    took = await lasted(session, chat_id)
    tools, opened = await _tools(session, chat_id), await _opened(session, chat_id)
    return [_message(row, tools, opened, pictures, started, took) for row in rows]


async def _tools(session: AsyncSession, chat_id: UUID) -> dict[UUID, list[ToolUsed]]:
    """By the turn or the work: what it called, and what the runs behind it did, in order."""
    behind = runs_behind(chat_id)
    calls = select(behind.c.said_by, ToolCall).join(ToolCall, ToolCall.run_id == behind.c.id).order_by(ToolCall.id)
    tools: dict[UUID, list[ToolUsed]] = {}
    for turn_id, call in (await session.execute(calls)).all():
        used = ToolUsed.model_validate(
            {"tool": call.tool, "status": call.status, "said": call.result or call.refusal}
            | {"code": code_of(call.tool, call.arguments), "output": call.output and unmarked(call.output)}
        )
        tools.setdefault(turn_id, []).append(used)
    return tools


async def _opened(session: AsyncSession, chat_id: UUID) -> dict[UUID, str]:
    """By the turn: the address the last of its tools opened."""
    behind = runs_behind(chat_id)
    calls = select(behind.c.said_by, ToolCall.opens).join(ToolCall, ToolCall.run_id == behind.c.id)
    calls = calls.where(ToolCall.opens.is_not(None)).order_by(ToolCall.id)
    return {turn_id: opens for turn_id, opens in (await session.execute(calls)).all() if opens}


def _message(  # noqa: PLR0913, PLR0917 - what each part of it is read from
    row: Row[Message, Any, bool],
    tools: dict[UUID, list[ToolUsed]],
    opened: dict[UUID, str],
    pictures: dict[UUID, list[PictureRef]],
    started: dict[UUID, Started],
    took: dict[UUID, float],
) -> MessageView:
    message, changed = row[0], row[2]
    run: Run | None = row[1]
    said: dict[str, Any] = {
        name: getattr(message, name) for name in ("id", "author", "text", "created_at", "ended", "reason", "over_limit")
    }
    # The marks around someone else's words are for models alone
    said["text"] = unmarked(message.text)
    said["pictures"] = pictures.get(message.id, [])
    work, pages = None, []
    # Without a run, no model was called: Jess had nothing prepared yet
    if message.author == "jess" and run is not None:
        theirs = started.get(run.id, Started())
        pages = theirs.pages
        work = ReplyWork(
            run_id=run.id,
            tools=tools.get(run.id, []),
            cost=run.cost + theirs.cost,
            seconds=took.get(run.id),
            background=run.works_for_id is not None,
            opens=opened.get(run.id),
            prepared_at=run.finished_at if run.chat_id is None and run.works_for_id is None else None,
            change_set_id=run.change_set_id if changed else None,
        )
    waits = message.author == "you" and message.run_id is None
    return MessageView(**said, waits=waits, work=work, pages=pages)
