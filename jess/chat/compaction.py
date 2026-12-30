"""
Compacting a long chat (tech §4.5, D98): its start is distilled into its items and the brain, then left out.

A typed answer says what to note on which item, which tasks to add, which facts to keep, and a summary. All of it is one
transaction, so nothing leaves the context before what it said is kept. When that fails, the chat goes on whole.
"""

import json
from collections.abc import Sequence
from datetime import date
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pydantic_ai.messages import ModelMessage, ModelRequest, TextPart, ToolCallPart, ToolReturnPart, UserPromptPart
from pydantic_ai.models import Model
from sqlalchemy import select, union, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.agents.history import restored
from jess.agents.prompts import prompt
from jess.agents.structured import structured
from jess.chat.remembered import KEEPS, cant_keep, keep_facts, pages_of_chat
from jess.chat.store import link_items, touch
from jess.commands.brain.keeping import NewFact
from jess.commands.captures.matching import same_title
from jess.commands.items.create import CreateItem
from jess.commands.items.log import EntryKind, write_to_log
from jess.commands.layer import Actor, execute
from jess.commands.runs.leases import HeldRun
from jess.commands.spaces import list_spaces
from jess.db.chat_models import Chat, ChatItem, Message
from jess.db.item_models import Item
from jess.db.run_models import RunSource
from jess.db.time_models import Run
from jess.outside.gate import Gate
from jess.outside.markers import cut, marked
from jess.parsing.keys import find_keys, without_keys
from jess.tools.loaded import Loaded, record_sources

# A chat is compacted once what was said takes half the model's context, at three bytes a token, or this many bytes
_MOST_BYTES, _BYTES_A_TOKEN = 300_000, 3
_RESULT_LENGTH = 2_000
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4_000)]


class ItemNote(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: UUID
    note: Text


class TaskSaid(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    space_id: UUID
    due: date | None = None


class Distilled(BaseModel):
    model_config = ConfigDict(extra="forbid")
    notes: Annotated[list[ItemNote], Field(max_length=30)] = []
    tasks: Annotated[list[TaskSaid], Field(max_length=30)] = []
    facts: Annotated[list[NewFact], Field(max_length=30)] = []
    summary: Text


def to_leave_out(rows: Sequence[tuple[UUID, list[Any]]], context_tokens: int | None) -> list[tuple[UUID, list[Any]]]:
    """
    The turns to compact: none while the chat is short, else all but the last that take a quarter of the room.

    `context_tokens`: None when the model's isn't known, as one no longer listed.
    """
    room = _MOST_BYTES if context_tokens is None else min(_MOST_BYTES, context_tokens * _BYTES_A_TOKEN // 2)
    sizes = [len(json.dumps(steps).encode()) for _, steps in rows]
    if sum(sizes) <= room:
        return []
    kept = 0
    for number in range(len(rows) - 1, -1, -1):
        kept += sizes[number]
        if kept > room // 4:
            return list(rows[: number + 1])
    return []


async def turns_said(session: AsyncSession, chat_id: UUID) -> list[tuple[UUID, list[Any]]]:
    query = select(Message.id, Message.steps).where(Message.chat_id == chat_id, Message.steps.is_not(None))
    return [(row.id, row.steps or []) for row in (await session.execute(query.order_by(Message.id))).all()]


async def compact(  # noqa: PLR0913 - what is distilled, and by what
    held: HeldRun, model: Model, chat: Chat, left_out: list[tuple[UUID, list[Any]]], *, name: str, gate: Gate
) -> None:
    """Distill these turns, save what they said, then leave them out. The stable part is made anew."""
    async with held.work().transaction() as session:
        items = {row.id: row.title for row in (await session.execute(_touched(chat.id))).all()}
        spaces = {space.id: space.name for space in await list_spaces(session)}
        # Before the model reads their titles: one from outside taints the run, so what it writes too
        await record_sources(session, held.id, Loaded(items=set(items)))

    def problem(answer: Distilled) -> str | None:
        unknown = [each.item_id for each in answer.notes if each.item_id not in items]
        unknown += [each.space_id for each in answer.tasks if each.space_id not in spaces]
        if unknown:
            return f"These ids aren't among those given: {', '.join(map(str, unknown))}"
        return cant_keep(answer.facts)

    before = f"Said before, in short:\n{chat.summary}\n\n" if chat.summary else ""
    known = "".join(f"- {key}: {value}\n" for key, value in (await gate.titles(items)).items()) or "None\n"
    where = "".join(f"- {key}: {value}\n" for key, value in spaces.items())
    # What another agent said is no reason to change your tasks or the brain: only the summary is kept
    only_summary = chat.agent_key_id is not None
    pages = "None" if only_summary else await pages_of_chat(gate, chat.id) or "None"
    said = "\n".join(_transcript(message) for _, steps in left_out for message in restored(steps))
    text = f"{before}Items:\n{known}\nSpaces:\n{where}\nPages:\n{pages}\n\nMessages:\n{said}"
    distilled = await structured(model, prompt("distill", name), text, Distilled, problem)
    if only_summary:
        distilled = Distilled(summary=distilled.summary)
    async with held.work(KEEPS | {CreateItem.command}).transaction() as session:
        tainted = (await session.execute(select(Run.tainted).where(Run.id == held.id))).scalar_one()
        for note in distilled.notes:
            await write_to_log(session, note.item_id, EntryKind.NOTE, _clean(note.note), actor=Actor.JESS)
        for task in distilled.tasks:
            if await same_title(session, _clean(task.title)) is not None:
                continue
            new = CreateItem(title=_clean(task.title), space_id=task.space_id, due=task.due, tainted=tainted)
            await link_items(session, chat.id, {(await execute(session, new, actor=Actor.JESS)).value.id})
        await keep_facts(session, [each.model_copy(update={"text": _clean(each.text)}) for each in distilled.facts])
        # What a tainted run writes is someone else's words too, also for the turns to come
        summary = _clean(distilled.summary)
        summary = marked(summary, held.mark) if tainted else summary
        gone = [message_id for message_id, _ in left_out]
        await session.execute(update(Message).where(Message.id.in_(gone)).values(steps=None))
        await touch(session, chat.id, summary=summary, stable=None)


def _touched(chat_id: UUID) -> Any:  # noqa: ANN401 - a select
    """The items the chat is linked to, and those its turns read."""
    linked = select(ChatItem.item_id).where(ChatItem.chat_id == chat_id)
    read = select(RunSource.item_id).join(Run, Run.id == RunSource.run_id)
    read = read.where(Run.chat_id == chat_id, RunSource.item_id.is_not(None))
    return select(Item.id, Item.title).where(Item.id.in_(union(linked, read))).order_by(Item.id)


def _clean(text: str) -> str:
    return without_keys(text, find_keys(text))


def _transcript(message: ModelMessage) -> str:
    who = "User" if isinstance(message, ModelRequest) else "You"
    lines = []
    for part in message.parts:
        if isinstance(part, UserPromptPart):
            said = part.content if isinstance(part.content, str) else "\n".join(map(str, part.content))
            lines.append(f"{who}: {said}")
        elif isinstance(part, TextPart):
            lines.append(f"{who}: {part.content}")
        elif isinstance(part, ToolCallPart):
            lines.append(f"Tool {part.tool_name}: {part.args_as_json_str()}")
        elif isinstance(part, ToolReturnPart):
            lines.append(f"Result of {part.tool_name}: {cut(part.model_response_str(), _RESULT_LENGTH)}")
    return "\n".join(lines)
