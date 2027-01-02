"""
Going through the notes of the meetings that ended, as a part of a routine (features §5b, §18b).

It starts a search for each meeting that started the routine, or that ended since it last ran, and shows nothing: what the
notes say comes later, as one card for each meeting.
"""

import re
from collections.abc import Sequence
from datetime import timedelta
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.after_meetings.attached import drives_with_notes
from jess.commands.after_meetings.meetings import read_meeting
from jess.commands.after_meetings.searching import search_notes
from jess.commands.layer import CommandError
from jess.commands.routines.events import MEETING, happened
from jess.commands.routines.kinds import Moment, PartKind, PartRow, no_rows, register_part
from jess.commands.routines.schedule import MeetingEnded
from jess.db.mcp_models import McpServerRow

# At a time you set, for those that ended since: a search is over a day after the meeting
_AT_MOST = timedelta(days=1)


class NotesSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    # The connections that may have the notes, beside a file attached to the event, by the names you gave them
    services: Annotated[
        tuple[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)], ...],
        Field(max_length=5),
    ] = ()


class NoSuchServiceError(CommandError):
    code = "no_such_service"

    def __init__(self, name: str) -> None:
        super().__init__(f"There is no connection named {name}")


class NowhereToLookError(CommandError):
    code = "nowhere_to_look"

    def __init__(self) -> None:
        super().__init__("Nothing you connected can give me the notes: let me see those in Drive, or name a connection")


async def _servers(session: AsyncSession, names: Sequence[str]) -> list[UUID]:
    rows = await session.execute(select(McpServerRow.name, McpServerRow.id).order_by(McpServerRow.id))
    known = {_key(name): server_id for name, server_id in rows}
    for name in names:
        if _key(name) not in known:
            raise NoSuchServiceError(name)
    return [known[_key(name)] for name in names]


def _key(name: str) -> str:
    return re.sub(r"\s+", " ", name).casefold()


async def _go_through(session: AsyncSession, settings: NotesSettings, moment: Moment) -> Sequence[PartRow]:
    servers = await _servers(session, settings.services)
    if not servers and not await drives_with_notes(session):
        raise NowhereToLookError
    keys = [each for each in moment.events if each.startswith(MEETING)]
    if not moment.events:
        # Its own, when you run it by hand
        which = moment.starts_on if isinstance(moment.starts_on, MeetingEnded) else MeetingEnded()
        since = max(moment.since or moment.now - _AT_MOST, moment.now - _AT_MOST)
        keys = [each.key for each in await happened(session, which, since, moment.now)]
    for key in keys:
        if (meeting := await read_meeting(session, key)) is not None:
            await search_notes(session, meeting, servers, moment.now)
    # Each has a card once its notes are there, and none is news before
    return []


PART = register_part(
    PartKind(
        "meetings.go_through",
        "Go through the notes of your meetings",
        NotesSettings,
        no_rows,
        of_run=_go_through,
        about="Shows nothing: each meeting that ended has one card, once its notes are there",
    )
)
