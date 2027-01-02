"""
What you write in a chat (features §9b, §18b; D96, D102).

A known key is taken out before anything is stored, and the answer says where it was: the app, which still has it, can
offer to save it. A configuration of another assistant is taken out whole, its keys to the vault. A string that only
looks random is refused until it is sent anyway. Then it starts a turn; or, while one is at work, it waits for that one
to read it, and can be removed until then. What you write in place of an answer drops the question.
"""

from dataclasses import dataclass, field
from typing import Annotated, Any
from uuid import UUID, uuid7

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.agents.finding_connections import connect_pasted
from jess.chat.pictures import MOST_PICTURES, CheckedPicture, NewPicture, add_pictures, checked_picture
from jess.chat.runs_of import of_chat
from jess.chat.store import add_message, close_lost, link_items, lock_chat, open_turn, touch, turn_at_work
from jess.commands.brain.pages import PagePath, read_content
from jess.commands.brain.paths import name_of
from jess.commands.items.common import get_item
from jess.commands.keys import MightBeKeyError
from jess.commands.layer import CommandError, NotFoundError
from jess.commands.mcp.finding.pasted import take_configurations
from jess.commands.mcp.local.taken import Found, FoundOnTheWeb, Refused
from jess.commands.models.picks import Pick
from jess.commands.models.prices import price_of
from jess.commands.runs.questions import drop_questions
from jess.commands.secrets.client import SecretsClient
from jess.commands.spaces import list_spaces
from jess.db.chat_models import Chat, ChatItem, Message
from jess.db.item_models import Item
from jess.db.time_models import Run
from jess.db.user import require_user
from jess.parsing.keys import FoundKey, find_keys, looks_random, without_keys

_TITLE_LENGTH = 80
# PostgreSQL stores no NUL
Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000, pattern=r"^[^\x00]*$")]
Pictures = Annotated[list[NewPicture], Field(max_length=MOST_PICTURES)]
Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000, pattern=r"^[^\x00]*$")]


class GuideContext(BaseModel):
    """The setup guide a chat was opened on (features §18c), in the words the app shows."""

    model_config = ConfigDict(extra="forbid")
    id: Annotated[str, StringConstraints(max_length=100)]
    name: Line
    steps: Annotated[list[Line], Field(min_length=1, max_length=30)]
    # The one you are at, from 1
    step: Annotated[int, Field(ge=1)]
    # What its last test found; None: it wasn't tested
    last_test: Line | None = None

    def without_keys(self) -> GuideContext:
        clean = {"id": _clean(self.id), "name": _clean(self.name), "steps": [_clean(each) for each in self.steps]}
        return self.model_copy(update=clean | {"last_test": self.last_test and _clean(self.last_test)})


class NewChat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # None: opened, with nothing said yet
    text: Words | None = None
    # Of what you see, with the text
    pictures: Pictures = []
    # The task or project on screen
    item_ids: Annotated[list[UUID], Field(max_length=20)] = []
    guide: GuideContext | None = None
    # The page of the brain on screen
    page: PagePath | None = None
    # Its own model, tried before those conversations use. None: it has none
    model: Pick | None = None
    send_anyway: bool = False


class NewMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Words
    pictures: Pictures = []
    send_anyway: bool = False


class Sent(BaseModel):
    chat_id: UUID
    message_id: UUID | None
    # The turn that answers, or that reads it at its next step. None: nothing was said
    run_id: UUID | None
    # It waits for the turn at work to read it: it can be removed until then
    waits: bool = False
    # The keys taken out, by where they were in the text you sent
    keys: list[FoundKey] = []


class AlreadyReadError(CommandError):
    code = "already_read"

    def __init__(self) -> None:
        super().__init__("I already read this one")


class MessageNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such message")


@dataclass(frozen=True)
class _Checked:
    text: str
    keys: list[FoundKey]
    pictures: list[CheckedPicture]
    # Of the configurations taken out of it, with their keys
    servers: list[Found | FoundOnTheWeb | Refused] = field(repr=False)


def _clean(text: str) -> str:
    return without_keys(text, find_keys(text))


def _checked(text: str, pictures: list[NewPicture], *, send_anyway: bool) -> _Checked:
    # First, whatever its keys look like
    pasted = take_configurations(text)
    text = pasted.text
    if not send_anyway and (places := _unknown(text)):
        raise MightBeKeyError(places)
    keys = find_keys(text)
    return _Checked(without_keys(text, keys), keys, [checked_picture(each) for each in pictures], pasted.servers)


def _unknown(text: str) -> list[tuple[int, int]]:
    """What looks random beside the keys it holds, which go anyway."""
    keys = find_keys(text)
    return [(a, b) for a, b in looks_random(text) if not any(a < key.end and key.start < b for key in keys)]


async def create_chat(session: AsyncSession, client: SecretsClient, new: NewChat) -> Sent:
    """`client`: for the keys of a configuration in it, which go to the vault."""
    checked = None if new.text is None else _checked(new.text, new.pictures, send_anyway=new.send_anyway)
    chat_id = await _open(session, new, checked)
    if checked is None:
        return Sent(chat_id=chat_id, message_id=None, run_id=None)
    return await _send(session, client, chat_id, checked)


async def open_chat(session: AsyncSession) -> UUID:
    """With nothing said yet, about nothing."""
    return await _open(session, NewChat(), None)


async def _open(session: AsyncSession, new: NewChat, checked: _Checked | None) -> UUID:
    if new.model is not None:
        await price_of(session, new.model)
    items = [await get_item(session, item_id) for item_id in new.item_ids]
    if new.page is not None:
        await read_content(session, new.page)
    guide = None if new.guide is None else new.guide.without_keys()
    title = (
        checked.text
        if checked
        else items[0].title
        if items
        else guide.name
        if guide
        else name_of(new.page)
        if new.page
        else "New chat"
    )
    kept = None if guide is None else guide.model_dump(mode="json")
    chat = Chat(
        user_id=await require_user(session), title=title_of(title), guide=kept, page=new.page, **_model(new.model)
    )
    chat.id = uuid7()
    session.add(chat)
    await session.flush()
    await link_items(session, chat.id, new.item_ids)
    return chat.id


def _model(pick: Pick | None) -> dict[str, str | None]:
    return {"place": pick and pick.place.value, "model": pick and pick.model}


def title_of(text: str) -> str:
    line = text.splitlines()[0].strip()
    return line if len(line) <= _TITLE_LENGTH else line[: _TITLE_LENGTH - 1].rstrip() + "…"


async def send(session: AsyncSession, client: SecretsClient, chat_id: UUID, new: NewMessage) -> Sent:
    return await _send(session, client, chat_id, _checked(new.text, new.pictures, send_anyway=new.send_anyway))


async def _send(session: AsyncSession, client: SecretsClient, chat_id: UUID, checked: _Checked) -> Sent:
    chat = await lock_chat(session, chat_id)
    await close_lost(session, chat_id)
    first = select(Message.id).where(Message.chat_id == chat_id).limit(1)
    untitled = chat.title == "New chat" and (await session.execute(first)).first() is None
    message_id = await add_message(session, chat_id, checked.text)
    await add_pictures(session, chat, message_id, checked.pictures)
    await drop_questions(session, chat_id=chat_id)
    at_work = await turn_at_work(session, chat_id)
    run_id = at_work or await open_turn(session, chat)
    await touch(session, chat_id, **({"title": title_of(checked.text)} if untitled else {}))
    if checked.servers:
        # Last: a message refused for another reason leaves no key in the vault, and a vault that doesn't answer no message
        await connect_pasted(session, client, chat_id, await _space_for(session, chat_id), checked.servers)
    waits = at_work is not None
    return Sent(chat_id=chat_id, message_id=message_id, run_id=run_id, waits=waits, keys=checked.keys)


async def _space_for(session: AsyncSession, chat_id: UUID) -> UUID:
    """That of the chat's first item, or your first one: you can change it before you connect."""
    of_chat = select(Item.space_id).join(ChatItem, ChatItem.item_id == Item.id).where(ChatItem.chat_id == chat_id)
    if (found := (await session.execute(of_chat.order_by(ChatItem.id).limit(1))).scalar_one_or_none()) is not None:
        return found
    return (await list_spaces(session))[0].id


async def remove_message(session: AsyncSession, chat_id: UUID, message_id: UUID) -> None:
    """Take back what no turn read yet."""
    await lock_chat(session, chat_id)
    mine: Any = (Message.id == message_id) & (Message.chat_id == chat_id)
    removed = delete(Message).where(mine, Message.author == "you", Message.run_id.is_(None)).returning(Message.id)
    if (await session.execute(removed)).first() is None:
        known = (await session.execute(select(Message.id).where(mine))).first()
        raise MessageNotFoundError if known is None else AlreadyReadError
    await touch(session, chat_id)


class ChangeChat(BaseModel):
    """What is given alone changes."""

    model_config = ConfigDict(extra="forbid")
    # None: those conversations use, again
    model: Pick | None = None
    guide: GuideContext | None = None


async def change_chat(session: AsyncSession, chat_id: UUID, change: ChangeChat) -> None:
    """From the next turn on."""
    await lock_chat(session, chat_id)
    values: dict[str, Any] = {}
    if "model" in change.model_fields_set:
        if change.model is not None:
            await price_of(session, change.model)
        values |= _model(change.model)
    if "guide" in change.model_fields_set:
        values["guide"] = None if change.guide is None else change.guide.without_keys().model_dump(mode="json")
    await touch(session, chat_id, **values)


async def delete_chat(session: AsyncSession, chat_id: UUID) -> None:
    """Its words go, those its runs' events hold too. What it changed and cost stays. Stop its turn and its work first."""
    await lock_chat(session, chat_id)
    await drop_questions(session, chat_id=chat_id)
    # A cut turn's run may hold where its script was
    await session.execute(update(Run).where(of_chat(chat_id), Run.state.is_not(None)).values(state=None))
    await session.execute(delete(Chat).where(Chat.id == chat_id))
