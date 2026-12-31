"""
The tools of the script that reads an app you connected for an import (tech §4.8), for its run alone.

They read that one app, and keep what it gives in the import's folder: no network of their own, no action of the app, and
nothing of yours. What the app says goes to the script and never to a model, so no check reads it here: the run counts as
one that read someone else's words from its start, and so does all that comes of it.
"""

import asyncio
import json
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import select

from jess.commands.from_apps.kept import Fetched
from jess.commands.from_apps.reading import Given, read_app
from jess.commands.importing.starting import NotGoingError
from jess.commands.imports.folder import Dumps
from jess.commands.imports.views import ImportState
from jess.db.import_app_models import ImportApp
from jess.db.import_models import ImportRow
from jess.outside.sources import Whose, declare
from jess.tools.registry import APP_IMPORTERS, Call, Result, tool

# As JSON, so that it fits in one message to a script (`shared.sandbox_frames.MOST_BYTES`)
_LONGEST_ANSWER, _LONGEST_REFUSAL = 900_000, 2_000
_AT_ONCE = 1_000
_Kind = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
_Id = Annotated[str, StringConstraints(min_length=1, max_length=300)]
_Path = Annotated[str, StringConstraints(min_length=1, max_length=2_000)]
_ToolName = Annotated[str, StringConstraints(min_length=1, max_length=200)]


class ReadAsked(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # As the app names it: one that only reads
    tool: _ToolName
    arguments: dict[str, Any] = {}


class Piece(BaseModel):
    """One thing of the app: a row of a table by its `fields`, or a page by its `path` and `text`."""

    model_config = ConfigDict(extra="forbid")
    kind: _Kind
    id: _Id
    fields: dict[str, Any] | None = None
    path: _Path | None = None
    text: str | None = None

    @model_validator(mode="after")
    def _one_way(self) -> Piece:
        page = self.path is not None and self.text is not None
        if page == (self.fields is not None) or (self.path is None) != (self.text is None):
            msg = "Give fields, or a path with a text"
            raise ValueError(msg)
        return self


class Unread(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: _Kind
    id: _Id
    # The app refused it, it is too long for one answer, or no tool gives it
    why: Literal["refused", "too_long", "not_given"]


class KeepAsked(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pieces: Annotated[list[Piece], Field(max_length=_AT_ONCE)] = []
    unread: Annotated[list[Unread], Field(max_length=_AT_ONCE)] = []
    # How many of a kind the app itself says there are, when it does
    counts: dict[_Kind, Annotated[int, Field(ge=0)]] = {}
    # Where to go on from, in words of the script's own, once these are kept
    place: Annotated[str, StringConstraints(max_length=10_000)] | None = None


class WhereAsked(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: _Kind | None = None
    ids: Annotated[list[_Id], Field(max_length=_AT_ONCE)] = []


class SaveAsked(ReadAsked):
    kind: _Kind
    id: _Id
    path: _Path


class AppAnswer(BaseModel):
    # What the app answered: JSON, most often
    text: str
    # It couldn't, and `text` may say why
    failed: bool = False
    # It was longer than a script gets at once: ask for less, or save it whole
    cut: bool = False
    # It gave a file, which only `import_app_save` keeps
    is_file: bool = False


class Kept(BaseModel):
    kept: int


class Where(BaseModel):
    # The last place it kept. None: it starts from the beginning
    place: str | None
    # Of the ids it asked about, those that are kept already
    there: list[str]


for each in (AppAnswer, Kept, Where):
    declare(each, Whose.YOURS)


async def _at_work(call: Call) -> tuple[UUID, Fetched]:
    """The app it reads, and what there is of it. The run is this import's, and the import isn't stopped."""
    query = select(ImportApp.import_id, ImportApp.server_id).join(ImportRow, ImportRow.id == ImportApp.import_id)
    query = query.where(ImportApp.run_id == call.held.id, ImportRow.state == ImportState.FETCHING)
    async with call.transaction() as session:
        found = (await session.execute(query.where(ImportRow.delete_asked.is_(False)))).one_or_none()
    if found is None or found.server_id is None:
        raise NotGoingError
    return found.server_id, Fetched(Dumps.configured().of(found.import_id))


def _told(given: Given) -> AppAnswer:
    text = given.text
    cut = len(json.dumps(text)) > _LONGEST_ANSWER
    while len(json.dumps(text)) > _LONGEST_ANSWER:
        text = text[: len(text) * 3 // 4]
    return AppAnswer(text=text, failed=given.failed, cut=cut, is_file=given.file is not None)


@tool(
    "import_app_read",
    "Read the app with one of its tools that only read, by the name the app gives it.",
    ReadAsked,
    answers=AppAnswer,
    given_to=APP_IMPORTERS,
    only_in_scripts=True,
)
async def read(call: Call, asked: ReadAsked) -> Result:
    server_id, _ = await _at_work(call)
    return Result(
        "Read the app",
        _told(await read_app(call.held.record, call.held.client, server_id, asked.tool, asked.arguments)),
    )


@tool(
    "import_app_keep",
    "Keep what was read of the app, what couldn't be, how many the app says there are, and where to go on from.",
    KeepAsked,
    answers=Kept,
    given_to=APP_IMPORTERS,
    only_in_scripts=True,
    unrecorded=True,
)
async def keep(call: Call, asked: KeepAsked) -> Result:
    _, fetched = await _at_work(call)
    notes = [
        *({"kind": each.kind, "id": each.id, "unread": each.why} for each in asked.unread),
        *({"kind": kind, "count": count} for kind, count in asked.counts.items()),
        *([] if asked.place is None else [{"place": asked.place}]),
    ]
    pieces = [each.model_dump(exclude_none=True) for each in asked.pieces]
    await asyncio.to_thread(fetched.keep, pieces, notes)
    return Result(f"Kept {len(pieces)}", Kept(kept=len(pieces)))


@tool(
    "import_app_where",
    "Where the script was when it stopped, and which of these things are kept already.",
    WhereAsked,
    answers=Where,
    given_to=APP_IMPORTERS,
    only_in_scripts=True,
    unrecorded=True,
)
async def where(call: Call, asked: WhereAsked) -> Result:
    _, fetched = await _at_work(call)
    index = await asyncio.to_thread(fetched.index)
    there = [each for each in asked.ids if asked.kind is not None and (asked.kind, each) in index.kept]
    return Result("Looked at what is kept", Where(place=index.place, there=there))


@tool(
    "import_app_save",
    "Read the app with one of its tools, and keep the whole answer as a page or a file: an attachment, or a long text.",
    SaveAsked,
    answers=AppAnswer,
    given_to=APP_IMPORTERS,
    only_in_scripts=True,
    # The path is a name of the app's
    unrecorded=True,
)
async def save(call: Call, asked: SaveAsked) -> Result:
    server_id, fetched = await _at_work(call)
    given = await read_app(call.held.record, call.held.client, server_id, asked.tool, asked.arguments)
    if given.failed:
        return Result("The app refused", AppAnswer(text=given.text[:_LONGEST_REFUSAL], failed=True))
    content = given.text.encode() if given.file is None else given.file
    await asyncio.to_thread(fetched.keep_file, asked.kind, asked.id, asked.path, content)
    return Result("Kept a file", AppAnswer(text="", is_file=given.file is not None))
