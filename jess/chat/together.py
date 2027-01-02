"""
The chat a task you do together opens when its time comes (features §9a): made by code, without a turn.

What Jess prepared is its first message, with the result beside it. The same chat each time the task's time comes, and
it is told again only what ended since. When nothing is prepared, it says so.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from pydantic_ai.messages import ModelRequest, UserPromptPart
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.agents.history import stored
from jess.chat.sending import title_of
from jess.chat.store import link_items, lock_chat, touch
from jess.commands.item_work.holding import HeldBy, held_by, read_known
from jess.commands.item_work.together import row_of
from jess.commands.items.common import OPEN_STATUSES
from jess.commands.series import clock
from jess.db.chat_models import Chat, Message
from jess.db.item_models import Item
from jess.db.item_work_models import ItemWork
from jess.db.planning_models import PlannedBlock
from jess.db.time_models import Run
from jess.db.together_models import TogetherTask
from jess.outside.markers import marked, new_mark

_PREPARING = "I'm still preparing my part."
_NOTHING = "I have nothing prepared for this."
_LIMIT = "I couldn't prepare my part: a spending limit is reached."
_FAILED = "I couldn't prepare my part."


class TogetherView(BaseModel):
    """The task a chat was opened for, at its time."""

    item_id: UUID
    # Done or dropped, or this time of a repeating one is over
    done: bool
    # Its time under way, or else the next one, or else the last. None: it has none
    block_id: UUID | None
    starts_at: datetime | None
    ends_at: datetime | None


@dataclass(frozen=True)
class Opened:
    chat_id: UUID
    # What the notification says under its title
    line: str


async def open_at_its_time(session: AsyncSession, item: Item) -> Opened:
    """In the transaction of the wake. No model is called."""
    occurrence = (await read_known(session, [item.id])).next_occurrence(item.id)
    row = await row_of(session, item.id, occurrence)
    if row.chat_id is None:
        chat = Chat(id=uuid.uuid7(), user_id=row.user_id, title=title_of(item.title))
        session.add(chat)
        await session.flush()
        await link_items(session, chat.id, [item.id])
        await session.execute(
            update(TogetherTask).where(TogetherTask.id == row.id).values(chat_id=chat.id, told_run_id=None)
        )
        await session.refresh(row)
    assert row.chat_id is not None  # noqa: S101 - made above
    going_on = select(ItemWork).where(ItemWork.item_id == item.id, ItemWork.together, ItemWork.state != "ended")
    work = (await session.scalars(going_on)).one_or_none()
    if work is not None:
        line = _LIMIT if work.state == "held" and await held_by(session, work) is HeldBy.LIMIT else _PREPARING
        await _say(session, row, f"{line} It comes here as soon as it's ready.")
    elif row.run_id is None:
        line = _NOTHING
        await _say(session, row, f"{line} Tell me where you want to start.")
    else:
        line = row.line or _FAILED
        await tell(session, row)
        await touch(session, row.chat_id)
    return Opened(row.chat_id, line)


async def tell(session: AsyncSession, row: TogetherTask) -> None:
    """What came of Jess's part, in its chat, once. The caller holds the row."""
    if row.chat_id is None or row.run_id is None or row.told_run_id == row.run_id:
        return
    text = row.says or f"{_FAILED} {row.failed}"
    await _say(session, row, text, row.run_id)
    await session.execute(update(TogetherTask).where(TogetherTask.id == row.id).values(told_run_id=row.run_id))
    await session.refresh(row)


async def _say(session: AsyncSession, row: TogetherTask, text: str, run_id: UUID | None = None) -> None:
    """A message of Jess's that no model wrote now. What its run read is the chat's from then on, and so its taint."""
    assert row.chat_id is not None  # noqa: S101 - its callers'
    await lock_chat(session, row.chat_id)
    tainted = run_id is not None and await session.scalar(select(Run.tainted).where(Run.id == run_id)) is not False
    ids = {"id": uuid.uuid7(), "user_id": row.user_id, "chat_id": row.chat_id, "run_id": run_id}
    steps = stored(
        [ModelRequest(parts=[UserPromptPart(content=_told(row, text, tainted=tainted, ended=run_id is not None))])]
    )
    await session.execute(insert(Message).values(**ids, author="jess", text=text, ended="answer", steps=steps))
    await touch(session, row.chat_id, **({"tainted": True} if tainted else {}))


def _told(row: TogetherTask, text: str, *, tainted: bool, ended: bool) -> str:
    """The same for the model of the turns to come. What was made goes with its run alone, whose taint and sources it has."""
    head = "[the time of a task done together came, and this chat was opened for it. You said first]"
    said = text
    if ended and row.made is not None:
        beside = f'[beside the chat, "{row.makes}", which you prepared. To change it there, use `task_work`]'
        said = f"{text}\n\n{beside}\n{row.made}"
    return f"{head}\n{marked(said, new_mark()) if tainted else said}"


async def together_of(session: AsyncSession, chat_id: UUID) -> TogetherTask | None:
    query = select(TogetherTask).where(TogetherTask.chat_id == chat_id).execution_options(populate_existing=True)
    return (await session.scalars(query)).one_or_none()


async def read_together(session: AsyncSession, chat_id: UUID) -> TogetherView | None:
    """None: the chat wasn't opened for a task you do together."""
    row = await together_of(session, chat_id)
    if row is None or (item := await session.get(Item, row.item_id, populate_existing=True)) is None:
        return None
    done = item.status not in OPEN_STATUSES
    if row.occurrence_id is not None:
        done |= (await read_known(session, [item.id])).next_occurrence(item.id) != row.occurrence_id
    block = None if done else await _block_of(session, item.id)
    return TogetherView(
        item_id=item.id,
        done=done,
        block_id=block and block.id,
        starts_at=block and block.starts_at,
        ends_at=block and block.ends_at,
    )


async def _block_of(session: AsyncSession, item_id: UUID) -> PlannedBlock | None:
    block, now = PlannedBlock, clock.now()
    query = select(block).where(block.item_id == item_id, block.starts_at.is_not(None))
    to_come = block.ends_at > now
    # Those to come first, the soonest first, then the last of those that passed
    order = (to_come.desc(), func.abs(func.extract("epoch", block.ends_at - now)), block.id)
    return (await session.scalars(query.order_by(*order).limit(1))).one_or_none()
