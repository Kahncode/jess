"""
Adding something: stored once under the id its device gave it, and never refused for something removed since.

A line you typed is a candidate item at once, in the same transaction, with what you said beside it (D109). The rest,
a long text, a recording, a picture, anything from outside, or a line while you have no space, waits for Jess to sort it.
"""

import asyncio
import uuid
from typing import Annotated, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from sqlalchemy import insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.files import CaptureFiles, WrongTypeError, type_of
from jess.commands.captures.queueing import queue_sorting
from jess.commands.captures.transcribing import transcribe
from jess.commands.captures.views import OWN_WORDS, CaptureState, CaptureView, Source, find_capture, get_capture, view
from jess.commands.items.common import OPEN_STATUSES, Priority
from jess.commands.items.create import CreateItem, example_space
from jess.commands.items.labels import CreateLabel, LabelItem
from jess.commands.layer import Actor, Command, Done, Executed, execute
from jess.db.capture_models import Capture
from jess.db.models import Item, Label, Space
from jess.db.user import require_user
from jess.jobs import defer

LINE_LENGTH = 500
MAX_LABELS = 50


def _without_nul(value: str) -> str:
    # The database takes every other character
    return value.replace("\0", "")


Said = Annotated[
    str,
    AfterValidator(_without_nul),
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100_000),
]


class Beside(BaseModel):
    """What you set beside it: a project gives its space."""

    space_id: UUID | None = None
    project_id: UUID | None = None
    priority: Priority | None = None
    label_ids: Annotated[list[UUID], Field(max_length=MAX_LABELS)] = []


class NewText(Beside):
    # Given by the device: sent again with the same one, it adds nothing
    id: UUID
    text: Said


class AddLine(Command[CaptureView], NewText):
    """A line you typed: a candidate item, waiting to be sorted."""

    command = "captures.add_line"

    async def apply(self, session: AsyncSession) -> Done[CaptureView]:
        new = CreateItem(title=self.text, space_id=self.space_id, parent_id=self.project_id, priority=self.priority)
        item = (await new.apply(session)).value
        await session.execute(update(Item).where(Item.id == item.id).values(state="candidate"))
        for label_id in self.label_ids:
            await LabelItem(item_id=item.id, label_id=label_id).apply(session)
        capture = await _insert(session, self, Source.TYPED, text=self.text, item_id=item.id)
        return Done(f'Added "{self.text}"', capture, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        space_id = await example_space(session)
        label = await execute(session, CreateLabel(name=f"Errand {uuid.uuid4().hex[:8]}"), actor=Actor.YOU)
        given = {"space_id": space_id, "priority": Priority.HIGH, "label_ids": [label.value.id]}
        return cls(id=uuid.uuid7(), text="Buy milk", **given)


async def add_text(session: AsyncSession, new: NewText, source: Source) -> Executed[CaptureView]:
    """Add what you typed or pasted, or was shared, once."""
    if (there := await _already(session, new.id)) is not None:
        return Executed(change_set_id=None, value=there)
    known = new.model_copy(update=(await _still_there(session, new)).model_dump())
    line = source is Source.TYPED and len(known.text) <= LINE_LENGTH and len(known.text.splitlines()) == 1
    # An item needs a space, and a new Jess may have none: the line then waits like the rest
    if line and known.space_id is not None:
        done = await execute(session, AddLine(**known.model_dump()), actor=Actor.YOU)
    else:
        done = Executed(change_set_id=None, value=await _insert(session, known, source, text=known.text))
    await queue_sorting(session, new.id)
    return done


class NewFile(Beside):
    id: UUID
    source: Source
    # What the device says it is
    media_type: str
    read_first: bool = False


async def add_file(session: AsyncSession, files: CaptureFiles, new: NewFile, content: bytes) -> CaptureView:
    """Add a recording, whose transcription is queued, or a picture, once."""
    if (there := await _already(session, new.id)) is not None:
        return there
    kind = type_of(content, new.media_type)
    recording = kind.reader is not None
    if new.source not in ({Source.VOICE, Source.SHARED} if recording else {Source.PICTURE, Source.SHARED}):
        raise WrongTypeError
    known = new.model_copy(update=(await _still_there(session, new)).model_dump())
    values = {"media_type": kind.media_type, "read_first": recording and new.read_first}
    state = CaptureState.WAITING if recording else CaptureState.TO_SORT
    capture = await _insert(session, known, new.source, state=state, **values)
    # Last: a file whose capture is then lost is swept (`transcribing.tidy`)
    await asyncio.to_thread(files.save, new.id, content)
    if recording:
        await defer(session, transcribe, capture_id=str(new.id))
    else:
        await queue_sorting(session, new.id)
    return capture


async def add_any_file(session: AsyncSession, new: NewFile, name: str, content: bytes) -> CaptureView:
    """Add a file of any kind, once: it is a source from now on, and there is nothing in the capture to sort."""
    from jess.commands.sources.adding import add_source  # noqa: PLC0415 - reading a source uses the captures' files

    if (there := await _already(session, new.id)) is not None:
        return there
    known = new.model_copy(update=(await _still_there(session, new)).model_dump())
    source = await add_source(session, name, content, known.space_id)
    return await _insert(session, known, Source.FILE, state=CaptureState.SORTED, source_id=source.id)


async def _already(session: AsyncSession, capture_id: UUID) -> CaptureView | None:
    """The capture of that id, if it was sent before: two at once take turns, until their transactions end."""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"capture:{capture_id}"}
    )
    there = await find_capture(session, capture_id)
    return None if there is None else view(there)


async def _still_there(session: AsyncSession, said: Beside) -> Beside:
    """
    What was said that still exists: it may have waited on a device for days, and is worth more than its project.

    Without a space, it goes in your first one, or in none while you have none.
    """
    project = select(Item.space_id).where(Item.id == said.project_id, Item.status.in_(OPEN_STATUSES))
    of_project = (await session.execute(project)).scalar_one_or_none()
    spaces = list((await session.execute(select(Space.id).order_by(Space.id))).scalars())
    space_id = of_project or (said.space_id if said.space_id in spaces else next(iter(spaces), None))
    labels = set((await session.execute(select(Label.id).where(Label.id.in_(said.label_ids)))).scalars())
    return Beside(
        space_id=space_id,
        project_id=said.project_id if of_project else None,
        priority=said.priority,
        label_ids=[each for each in dict.fromkeys(said.label_ids) if each in labels],
    )


async def _insert(
    session: AsyncSession,
    new: NewText | NewFile,
    source: Source,
    *,
    state: CaptureState = CaptureState.TO_SORT,
    **values: object,
) -> CaptureView:
    said = new.model_dump(include={"id", *Beside.model_fields})
    row = {"user_id": await require_user(session), "source": source, "outside": source not in OWN_WORDS, "state": state}
    await session.execute(insert(Capture).values(**said, **row, **values))
    return view(await get_capture(session, new.id))
