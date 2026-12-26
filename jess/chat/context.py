"""
What a chat's model reads (tech §4.5), in one order, so that the provider's cache holds.

1. The stable part: the prompt, how to work with you, yours then that of the space of the chat's item, your soul file,
   then the tools. Kept with the chat until it is compacted, so it is byte for byte the same in every turn: what you
   save meanwhile is read from then on.
2. The boundary of the cache (`jess.agents.loop`).
3. What was said, then what is true now: the time, the chat's items or page of the brain, your scheduling rules, the guide you are on. Each
   is given again only once it changed, so nothing said before is rewritten.
"""

import json
from collections.abc import Iterable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from pydantic_ai.messages import ModelMessage, ModelRequest, UserPromptPart
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.agents.history import restored, settled
from jess.agents.prompts import prompt
from jess.ai.failures import RequestRefusedError
from jess.assistant import assistant_name
from jess.chat.pictures import with_pictures
from jess.chat.store import linked_items, touch
from jess.commands.agreement.soul import read_soul
from jess.commands.agreement.texts import how_to_work
from jess.commands.brain.page import Page
from jess.commands.brain.recorded import brain_files, in_files
from jess.commands.decisions.views import item_space
from jess.commands.items.read import read_item
from jess.commands.scheduling.rules import list_rules
from jess.commands.settings import read_settings
from jess.db.chat_models import Chat, Message
from jess.jobs import Work
from jess.outside.gate import Gate
from jess.outside.markers import alike, cut
from jess.outside.pages import tell_page
from jess.tools.loaded import Loaded, loaded_in, record_sources

# The budget of what is true now: the first items of the chat, each cut at this many characters
_MOST_ITEMS, _ITEM_LENGTH = 5, 12_000


async def stable_part(session: AsyncSession, chat: Chat, data: Path | None) -> str:
    if chat.stable is not None:
        return chat.stable
    stable = prompt("chat", await assistant_name(session, data))
    items = await linked_items(session, chat.id)
    if working := await how_to_work(session, await item_space(session, items[0] if items else None)):
        stable += f"\n\n{working}"
    if soul := (await read_soul(session)).body.strip():
        stable += f"\n\n# How the user wants you to talk\n\n{soul}"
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


async def true_now(
    session: AsyncSession, chat: Chat, about: Sequence[str], history: Sequence[ModelMessage], now: datetime
) -> list[str]:
    """What changed since it was last given, the time always. `about`: what the chat is on (`items_now`, `page_now`)."""
    zone = ZoneInfo((await read_settings(session)).home_time_zone or "UTC")
    given = [now.astimezone(zone).strftime(f"It is %A %Y-%m-%d %H:%M, {zone.key}.")]
    blocks = [*about, _block("scheduling rules", _json(await list_rules(session)))]
    if chat.guide is not None:
        blocks.append(_block("setup guide", json.dumps(chat.guide, ensure_ascii=False)))
    return given + [each for each in blocks if not alike(_last_like(history, each) or "", each)]


async def items_now(work: Work, gate: Gate, chat_id: UUID) -> str:
    """
    The items the chat is about, sources of its run, their words from outside checked and marked.

    Before the turn's own transaction: a check calls a model.
    """
    async with work.transaction() as session:
        items = [await read_item(session, each) for each in (await linked_items(session, chat_id))[:_MOST_ITEMS]]
    said = []
    for item in items:
        loaded = loaded_in(item)
        shown = await gate.answer(item, loaded.items, loaded.whole)
        loaded.untrusted |= shown.untrusted
        async with work.transaction() as session:
            await record_sources(session, gate.held.id, loaded)
        kept = {name: each for name, each in shown.content.items() if each is not None}
        said.append(cut(json.dumps(kept, ensure_ascii=False), _ITEM_LENGTH))
    return _block("items of this chat", "\n".join(said) or "None")


async def page_now(work: Work, gate: Gate, path: str | None) -> list[str]:
    """The page of the brain the chat was opened on, as it is now. What someone else claims there taints the run."""
    if path is None:
        return []
    async with work.transaction() as session:
        files = brain_files(session)
    content = await in_files(lambda: files.read(path))
    if content is None:
        return [_block("page of the brain", f"{path}: it was deleted, renamed or not written yet")]
    told = await tell_page(gate, path, Page.read(content))
    async with work.transaction() as session:
        await record_sources(session, gate.held.id, Loaded(untrusted=told.untrusted))
    return [_block("page of the brain", f"{path}\n{cut(told.text, _ITEM_LENGTH)}")]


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
