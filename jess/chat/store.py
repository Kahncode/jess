"""
The rows of chats.

Whoever starts, ends or joins a turn holds the chat's row, so a chat has one turn at a time, and a message is read by
the turn at work or by the next, never by both or neither.
"""

import uuid
from collections.abc import Collection, Sequence
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.chat.pictures import Unread, pictures_of
from jess.chat.scripts_asked import still_kept
from jess.commands.layer import NotFoundError
from jess.commands.runs.events import add_event
from jess.commands.runs.leases import NewRun, RunKind, open_run
from jess.commands.runs.parking import carry_sources
from jess.db.agent import may_talk
from jess.db.agent_models import AgentKeyRow
from jess.db.chat_models import Chat, ChatItem, HandedWork, Message
from jess.db.item_models import Item
from jess.db.models import Change
from jess.db.routine_models import RoutineRunPart
from jess.db.run_models import RunEvent
from jess.db.time_models import Run
from jess.db.user import require_user
from jess.db.writing_models import WritingInterview
from jess.tools.grants import grants_for
from jess.tools.loaded import Loaded, record_sources

type Ending = Literal["answer", "stopped", "failed", "interrupted"]


class ChatNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such chat")


async def lock_chat(session: AsyncSession, chat_id: UUID) -> Chat:
    query = select(Chat).where(Chat.id == chat_id).with_for_update().execution_options(populate_existing=True)
    if (chat := (await session.execute(query)).scalar_one_or_none()) is None:
        raise ChatNotFoundError
    return chat


async def touch(session: AsyncSession, chat_id: UUID, **values: Any) -> None:  # noqa: ANN401 - the chat's columns
    """Something was said: open screens hear of it."""
    await session.execute(update(Chat).where(Chat.id == chat_id).values(**values, updated_at=func.clock_timestamp()))


async def link_items(session: AsyncSession, chat_id: UUID, item_ids: Collection[UUID]) -> None:
    """Link those that are there."""
    known = (await session.execute(select(Item.id).where(Item.id.in_(item_ids)).order_by(Item.id))).scalars().all()
    if known:
        shared = {"user_id": await require_user(session), "chat_id": chat_id}
        rows = [{"id": uuid.uuid7(), **shared, "item_id": item_id} for item_id in known]
        await session.execute(insert(ChatItem).on_conflict_do_nothing(), rows)


async def linked_items(session: AsyncSession, chat_id: UUID) -> list[UUID]:
    # Those this transaction sees: in a chat of an agent, those of its key's spaces
    query = select(ChatItem.item_id).join(Item, Item.id == ChatItem.item_id)
    query = query.where(ChatItem.chat_id == chat_id).order_by(ChatItem.id)
    return list((await session.execute(query)).scalars())


async def add_message(session: AsyncSession, chat_id: UUID, text: str, own_words: str | None = None) -> UUID:
    """What you wrote. `own_words`: those of yours in it, for a text Jess wrote around your answer to a card. None: all are."""
    message_id = uuid.uuid7()
    values = {"id": message_id, "user_id": await require_user(session), "chat_id": chat_id, "author": "you"}
    await session.execute(insert(Message).values(**values, text=text, own_words=own_words))
    return message_id


async def add_agents_message(session: AsyncSession, chat: Chat, text: str) -> UUID:
    """What the agent of the chat wrote: never yours."""
    message_id = uuid.uuid7()
    values = {"id": message_id, "user_id": await require_user(session), "chat_id": chat.id, "author": "agent"}
    await session.execute(insert(Message).values(**values, text=text))
    return message_id


def _unread(chat_id: UUID, author: str) -> Any:  # noqa: ANN401 - a condition
    return and_(Message.chat_id == chat_id, Message.author == author, Message.run_id.is_(None))


async def _next_author(session: AsyncSession, chat: Chat) -> str | None:
    """Who wrote the oldest unread message: a turn answers you, or the agent, never both. None: nobody waits."""
    authors = ["you"]
    if chat.agent_key_id is not None and may_talk(await session.get_one(AgentKeyRow, chat.agent_key_id)):
        authors.append("agent")
    unread = Message.chat_id == chat.id, Message.author.in_(authors), Message.run_id.is_(None)
    oldest = select(Message.author).where(*unread).order_by(Message.id).limit(1)
    return (await session.execute(oldest)).scalar_one_or_none()


async def read_unread(session: AsyncSession, chat_id: UUID, run_id: UUID) -> list[Unread]:
    """
    What was written that no turn read yet, by whoever this one answers: this one does. The oldest first.

    A picture is outside material (tech §5.6): it taints the turn before anything of it reaches the model.
    """
    key = (await session.execute(_asking(run_id))).scalar_one_or_none()
    author = "you" if key is None else "agent"
    read = update(Message).where(_unread(chat_id, author)).values(run_id=run_id).returning(Message.id, Message.text)
    said = sorted((message_id, text) for message_id, text in (await session.execute(read)).all())
    if key is not None and said and not key.trusted:
        # Someone else's words, for all anyone knows
        await record_sources(session, run_id, Loaded(untrusted=True))
    pictures = await pictures_of(session, [message_id for message_id, _ in said])
    if pictures:
        await record_sources(session, run_id, Loaded(untrusted=True))
    return [Unread(message_id, text, pictures.get(message_id, ()), key and key.name) for message_id, text in said]


def _asking(run_id: UUID) -> Any:  # noqa: ANN401 - a select
    return select(AgentKeyRow).join(Run, Run.agent_key_id == AgentKeyRow.id).where(Run.id == run_id)


async def turn_at_work(session: AsyncSession, chat_id: UUID) -> UUID | None:
    query = select(Run.id).where(
        Run.chat_id == chat_id,
        Run.status == "running",
        or_(Run.lease_expires_at.is_(None), Run.lease_expires_at > func.clock_timestamp()),
    )
    return (await session.execute(query)).scalar_one_or_none()


async def _purpose(session: AsyncSession, chat_id: UUID) -> str:
    """What the chat is for, which says its tools: a part of a routine, the interview about how you write, or anything."""
    of_part, of_interview = (
        exists().where(each.chat_id == chat_id).label(name)
        for each, name in ((RoutineRunPart, "routine_part"), (WritingInterview, "interview"))
    )
    found = (await session.execute(select(of_part, of_interview))).one()
    return "routine_part" if found.routine_part else "interview" if found.interview else "chat"


async def open_turn(session: AsyncSession, chat: Chat) -> UUID | None:
    """A turn that will read what is unread; None: nothing is. Whoever calls starts it once this is committed."""
    if (author := await _next_author(session, chat)) is None:
        return None
    asked_by = chat.agent_key_id if author == "agent" else None
    items = await linked_items(session, chat.id)
    before = select(Run.id, Run.started_at).where(Run.chat_id == chat.id).order_by(Run.id.desc()).limit(1)
    last = (await session.execute(before)).first()
    purpose = "agent" if asked_by else "agents_chat" if chat.agent_key_id else await _purpose(session, chat.id)
    new = NewRun(
        RunKind.AGENT,
        "chat",
        grants=grants_for(RunKind.AGENT, purpose),
        item_id=items[0] if items else None,
        chat_id=chat.id,
        agent_key_id=asked_by,
        tainted=chat.tainted,
    )
    run_id = await open_run(session, new)
    if last is not None:
        # And of the work that reported since: its report is what this turn reads
        reported = select(HandedWork.run_id).where(
            HandedWork.chat_id == chat.id,
            HandedWork.ended_at >= last.started_at,
            # What an import read is on its cards, not here
            HandedWork.import_id.is_(None),
        )
        for each in (last.id, *(await session.execute(reported)).scalars()):
            await carry_sources(session, each, run_id)
    # And of what prepared the task it was opened for (`jess.chat.together`), told before its first turn or since
    told = select(Message.run_id).join(Run, Run.id == Message.run_id).distinct()
    told = told.where(Message.chat_id == chat.id, Message.author == "jess", Run.chat_id.is_(None))
    for each in (await session.scalars(told.where(Run.works_for_id.is_(None)))).all():
        if each is not None:
            await carry_sources(session, each, run_id)
    return run_id


async def add_reply(  # noqa: PLR0913 - a reply's columns
    session: AsyncSession,
    chat_id: UUID,
    run_id: UUID,
    *,
    ended: Ending,
    text: str,
    steps: Sequence[Any],
    reason: dict[str, Any] | None = None,
    over_limit: dict[str, Any] | None = None,
) -> None:
    """What the turn, or work the chat handed over, left, whatever ended it, with the items it wrote and whether it read others' words."""
    values = {"id": uuid.uuid7(), "user_id": await require_user(session), "chat_id": chat_id, "author": "jess"}
    said = {"text": text, "run_id": run_id, "ended": ended, "reason": reason, "over_limit": over_limit}
    await session.execute(insert(Message).values(**values, **said, steps=list(steps)))
    wrote = select(Change.row_id).join(Run, Run.change_set_id == Change.change_set_id)
    wrote = wrote.where(Run.id == run_id, Change.table_name == "items")
    await link_items(session, chat_id, set((await session.execute(wrote)).scalars()))
    tainted = (await session.execute(select(Run.tainted).where(Run.id == run_id))).scalar_one()
    await touch(session, chat_id, **({"tainted": True} if tainted else {}))


async def text_so_far(session: AsyncSession, run_id: UUID) -> str:
    """The reply as its events tell it: what a client that follows them shows."""
    kinds = RunEvent.kind.in_(("tokens", "restart"))
    query = select(RunEvent.kind, RunEvent.data).where(RunEvent.run_id == run_id, kinds).order_by(RunEvent.seq)
    text = ""
    for kind, data in (await session.execute(query)).all():
        text = data["text"] if kind == "restart" else text + data["text"]
    return text.strip()


async def close_lost(session: AsyncSession, chat_id: UUID, *, nothing_runs: bool = False) -> None:
    """
    Give each turn that ended without a reply the one it had begun: stopped, or cut with its process.

    `nothing_runs`: this process just started, so no turn is at work, whatever its lease says.
    """
    replied = exists().where(Message.run_id == Run.id, Message.author == "jess")
    expired = Run.lease_expires_at <= func.clock_timestamp()
    lost = or_(Run.status.in_(("stopped", "interrupted")), Run.status == "running" if nothing_runs else expired)
    query = (
        select(Run)
        .where(Run.chat_id == chat_id, Run.status != "finished", ~replied, lost)
        .order_by(Run.id)
        .with_for_update()
    )
    for run in (await session.execute(query.execution_options(populate_existing=True))).scalars().all():
        status = run.status
        if status == "running":
            status = "interrupted"
            ended = update(Run).where(Run.id == run.id).values(status=status, fence_token=Run.fence_token + 1)
            await session.execute(ended)
            await add_event(session, run.id, "status", {"status": status})
        ending: Ending = "stopped" if status == "stopped" else "interrupted"
        steps = (run.state or {}).get("history", [])
        await add_reply(session, chat_id, run.id, ended=ending, text=await text_so_far(session, run.id), steps=steps)
        # Stop ends the script that asked too; cut, it goes on in the next turn
        left = still_kept(run.state or {}) if ending == "interrupted" else None
        await session.execute(update(Run).where(Run.id == run.id).values(state=left))
