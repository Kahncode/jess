"""
What a chat's model reads (tech §4.5), in one order, so that the provider's cache holds.

1. The stable part: the prompt, an interview's its own, how to work with you, yours then that of the space of the
   chat's item, your soul file, the indexes of the scripts and the skills, the core facts, then the tools. Kept with the chat until it is compacted, so it is byte for byte the same in every
   turn: what you save meanwhile is read from then on.
2. The boundary of the cache (`jess.agents.loop`).
3. What was said, then what is true now: the time, the chat's items, card of the Inbox or page of the brain, your scheduling rules, how the
   interview about your writing goes, the work it handed over, the guide you are on, and the core facts once they aren't those of the stable part.
   Each is given again only once it changed, so nothing said before is rewritten.
"""

import json
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from pydantic_ai.messages import ModelMessage, ModelRequest, UserPromptPart
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.agents.about_items import ITEM_LENGTH, tell_items
from jess.agents.history import restored, settled
from jess.agents.prompts import prompt
from jess.ai.failures import RequestRefusedError
from jess.assistant import assistant_name
from jess.chat.cards_told import tell_cards
from jess.chat.pictures import with_pictures
from jess.chat.routines import before_part, routine_part
from jess.chat.runs_of import live_work
from jess.chat.store import linked_items, touch
from jess.commands.agreement.soul import read_soul
from jess.commands.agreement.texts import how_to_work
from jess.commands.brain import core
from jess.commands.brain.loaded import pages_now
from jess.commands.decisions.views import item_space
from jess.commands.library.listing import script_index, spaces_of
from jess.commands.runs.leases import HeldRun
from jess.commands.scheduling.rules import list_rules
from jess.commands.settings import read_settings
from jess.commands.skills.listing import skill_index
from jess.commands.writing.interviews import interview_of, interview_so_far
from jess.db.chat_models import Chat, Message
from jess.jobs import Work
from jess.outside.gate import Gate
from jess.outside.markers import alike, cut
from jess.tools.loaded import CORE_LOADED, Loaded, loaded_in, record_sources

# The budget of what is true now: the first items of the chat, each cut (`tell_items`)
_MOST_ITEMS = 5
_WORK = "work in the background now"


async def stable_part(session: AsyncSession, chat: Chat, data: Path | None, core_facts: str | None) -> str:
    if chat.stable is not None:
        return chat.stable
    name = await assistant_name(session, data)
    interview = await interview_of(session, chat.id) is not None
    stable = prompt("interview" if interview else "chat", name)
    if part := await routine_part(session, chat.id, name):
        stable += f"\n\n{part}"
    if chat.agent_key_id is not None:
        stable += f"\n\n{prompt('agents-chat', name)}"
    items = await linked_items(session, chat.id)
    if working := await how_to_work(session, await item_space(session, items[0] if items else None)):
        stable += f"\n\n{working}"
    if soul := (await read_soul(session)).body.strip():
        stable += f"\n\n# How the user wants you to talk\n\n{soul}"
    spaces = await spaces_of(session, item_id=None, chat_id=chat.id)
    # An interview has no tool to run one, nor has a chat of another agent
    if not interview and chat.agent_key_id is None and (scripts := await script_index(session, spaces)):
        stable += f"\n\n{scripts}"
    if (
        not interview
        and chat.agent_key_id is None
        and (skills := await skill_index(session, spaces, datetime.now(UTC)))
    ):
        stable += f"\n\n{skills}"
    if core_facts:
        stable += f"\n\n{core_facts}"
    await touch(session, chat.id, stable=stable)
    return stable


async def said_so_far(session: AsyncSession, chat: Chat, *, sees: bool) -> list[ModelMessage]:
    """
    What the turns before exchanged, after what is left of those compacted. A model that `sees` has its pictures.

    Once a request was refused, the pictures it had stay marks: any may be why, and would have every later one refused.
    """
    query = (
        select(Message.steps, Message.reason)
        .where(Message.chat_id == chat.id, Message.steps.is_not(None))
        .order_by(Message.id)
    )
    history: list[ModelMessage] = []
    if chat.summary:
        history.append(ModelRequest(parts=[UserPromptPart(content=_block("earlier in this chat", chat.summary))]))
    refused = 0
    for steps, reason in (await session.execute(query)).all():
        history += settled(restored(steps or []))
        if reason and reason["code"] == RequestRefusedError.code:
            refused = len(history)
    if not sees:
        return history
    return [*history[:refused], *await with_pictures(session, chat.id, history[refused:])]


async def core_facts_now(session: AsyncSession, run_id: UUID) -> str | None:
    """The core facts, a source of the run. None: they can't be read now."""
    if facts := await core.core_facts(session):
        await record_sources(session, run_id, Loaded(pages=CORE_LOADED))
    return facts


def core_facts_changed(stable: str, core_facts: str | None, history: Sequence[ModelMessage]) -> list[str]:
    """Them, once the model's last word on them, in the stable part or since, is another."""
    if core_facts is None:
        return []
    block = _block("core facts, which replace those above", core_facts or "None")
    if (last := _last_like(history, block)) is not None:
        return [] if last == block else [block]
    # The last thing in it, whole: without its last fact, the page is still a part of what it was
    same = stable.endswith(core_facts) if core_facts else core.HEADING not in stable
    return [] if same else [block]


async def true_now(
    session: AsyncSession, chat: Chat, about: Sequence[str], history: Sequence[ModelMessage], now: datetime
) -> list[str]:
    """What changed since it was last given, the time always. `about`: what the chat is on (`about_now`)."""
    zone = ZoneInfo((await read_settings(session)).home_time_zone or "UTC")
    given = [now.astimezone(zone).strftime(f"It is %A %Y-%m-%d %H:%M, {zone.key}.")]
    # A rule may name anyone, or a calendar of any space
    rules = [] if chat.agent_key_id else [_block("scheduling rules", _json(await list_rules(session)))]
    blocks = [*about, *rules]
    if (interview := await interview_of(session, chat.id)) is not None:
        blocks.append(_block("interview", json.dumps(await interview_so_far(session, interview), ensure_ascii=False)))
    if (work := _block(_WORK, await _work_now(session, chat.id))) != _block(_WORK, "None") or _last_like(history, work):
        blocks.append(work)
    if chat.guide is not None:
        blocks.append(_block("setup guide", json.dumps(chat.guide, ensure_ascii=False)))
    return given + [each for each in blocks if not alike(_last_like(history, each) or "", each)]


async def _work_now(session: AsyncSession, chat_id: UUID) -> str:
    """By the names a turn gave it: where it is may be someone else's words."""
    how = {"working": "at work", "waiting": "waits for the user"}
    return "\n".join(f"- {each.title}: {how[each.state]}" for each in await live_work(session, chat_id)) or "None"


async def about_now(held: HeldRun, gate: Gate, chat: Chat) -> list[str]:
    """What the chat is on: its items, its card of the Inbox, the page it was opened on, and for a part of a routine what came before it."""
    items = await items_now(held.work(), gate, chat.id)
    return [
        items,
        *await cards_now(held.work(), gate, chat.id),
        *await page_now(held.work(), gate, chat.page),
        *await before_part(held, gate, chat.id),
    ]


async def items_now(work: Work, gate: Gate, chat_id: UUID) -> str:
    """
    The items the chat is about, sources of its run, their words from outside checked and marked.

    Before the turn's own transaction: a check calls a model.
    """
    async with work.transaction() as session:
        about = (await linked_items(session, chat_id))[:_MOST_ITEMS]
    said = await tell_items(work, gate, about)
    return _block("items of this chat", "\n".join(said) or "None")


async def cards_now(work: Work, gate: Gate, chat_id: UUID) -> list[str]:
    """The card of the Inbox the chat is about, and what was answered in it: sources of its run, checked and marked."""
    if (told := await tell_cards(work, gate, chat_id)) is None:
        return []
    in_hand, closed = told
    return [_block("inbox card", in_hand), _block("inbox cards before it", closed)]


async def page_now(work: Work, gate: Gate, path: str | None) -> list[str]:
    """The page of the brain the chat was opened on, as it is now: a source of its run, checked and marked as a tool's."""
    if path is None:
        return []
    async with work.transaction() as session:
        pages = await pages_now(session)
        if path not in pages.content:
            # Without its name, which may be someone else's words
            return [_block("page of the brain", "It was deleted, renamed or not written yet")]
        page = pages.read(path)
        await record_sources(session, gate.held.id, loaded_in(page))
    shown = (await gate.answer(page, ())).content
    return [_block("page of the brain", f"{shown['path']}\n{cut(shown['text'], ITEM_LENGTH)}")]


def _json(models: Iterable[BaseModel]) -> str:
    return "\n".join(each.model_dump_json(exclude_none=True) for each in models) or "None"


def _head(name: str) -> str:
    return f"[{name}]\n"


def _block(name: str, content: str) -> str:
    return _head(name) + content


def _last_like(history: Sequence[ModelMessage], block: str) -> str | None:
    head = block[: block.index("\n") + 1]
    for message in reversed(history):
        for part in reversed(message.parts):
            content: Any = part.content if isinstance(part, UserPromptPart) else ()
            for each in (content,) if isinstance(content, str) else reversed(content):
                if isinstance(each, str) and each.startswith(head):
                    return each
    return None
