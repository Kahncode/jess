"""
The notes of a meeting that are only linked (tech §2.9), read where they are each time: their text goes to no table.

They are a file of a Drive, or what one read of a connected service answers.
"""

import json
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select

from jess.commands.after_meetings.meetings import read_meeting
from jess.commands.layer import CommandError
from jess.commands.mcp.using import ToolNotUsableError, read_whole, usable_tools
from jess.commands.runs.leases import HeldRun
from jess.commands.sources.passages import passages
from jess.db.mcp_models import McpServerRow
from jess.db.notes_search_models import NotesSearch
from jess.db.plain import plain
from jess.db.source_models import SourceRow
from jess.providers.files import OfEvent

# What a segment of them names as its part: they have but one
NOTES = "notes"


class NotesUnreadableError(CommandError):
    code = "notes_unreadable"

    def __init__(self) -> None:
        super().__init__("The service didn't give these notes now")


class NotesPassage(BaseModel):
    """A passage of notes that are only linked, as they are there now: always someone else's words."""

    source_id: UUID
    name: str
    position: int
    text: str
    untrusted: bool = True


def call_named(tool: str, arguments: dict[str, Any]) -> str:
    """How a source names what a service answered: the read that gives it."""
    return json.dumps({"tool": tool, "arguments": arguments}, sort_keys=True)


def text_of(answered: str) -> str:
    """What a service answered, as its reader would see it: many answer in JSON, with a line's end spelled out."""
    try:
        said = json.loads(answered)
    except ValueError:
        return answered
    return "\n".join(_lines(said)) if isinstance(said, dict | list) else answered


def _lines(said: object, name: str = "") -> list[str]:
    if isinstance(said, dict):
        return [line for key, each in said.items() for line in _lines(each, str(key))]
    if isinstance(said, list):
        return [line for each in said for line in _lines(each, name)]
    return [f"{name}: {said}" if name else str(said)] if said not in (None, "") else []


async def read_notes(held: HeldRun, source: SourceRow) -> str:
    """Raises a `CommandError`, as they may be gone, or the service may not answer."""
    assert source.connection_id is not None  # noqa: S101 - a constraint
    assert source.external_id is not None  # noqa: S101 - the same
    async with held.record.transaction() as session:
        is_server = select(McpServerRow.id).where(McpServerRow.id == source.connection_id)
        of_server = (await session.execute(is_server)).first() is not None
        tools = await usable_tools(session) if of_server else []
    if not of_server:
        from jess.commands.drive.reading import parts_of  # noqa: PLC0415 - a Drive's files use the sources, which use this
        from jess.commands.drive.views import FileRef  # noqa: PLC0415

        ref = FileRef(connection_id=source.connection_id, file_id=source.external_id)
        _, parts = await parts_of(held, ref, await _attached_to(held, source))
        return plain("\n\n".join(text for _, text in parts))
    call = json.loads(source.external_id)
    named = (each for each in tools if each.server_id == source.connection_id and each.name == call["tool"])
    if (tool := next(named, None)) is None:
        raise ToolNotUsableError
    text, failed = await read_whole(held.record, held.client, tool, call["arguments"])
    if failed:
        raise NotesUnreadableError
    return text_of(text)


async def _attached_to(held: HeldRun, source: SourceRow) -> OfEvent | None:
    """The meeting's event, which may be the only reason why Jess may read the file."""
    query = select(NotesSearch.key).where(NotesSearch.source_id == source.id).order_by(NotesSearch.id.desc()).limit(1)
    async with held.record.transaction() as session:
        key = (await session.execute(query)).scalar_one_or_none()
        meeting = None if key is None else await read_meeting(session, key)
    copies = () if meeting is None else meeting.copies
    return next((event for connection_id, event in copies if connection_id == source.connection_id), None)


async def read_linked(
    held: HeldRun, source: SourceRow, position: int, limit: int
) -> tuple[list[NotesPassage], int | None]:
    """Some of its passages from a position, and where the rest is."""
    found = passages([("", await read_notes(held, source))])
    last = position + limit
    shown = [
        NotesPassage(source_id=source.id, name=source.name, position=at, text=each.text)
        for at, each in enumerate(found)
    ]
    return shown[position:last], last if last < len(found) else None
