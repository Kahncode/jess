"""`/api/sources`: the files you added, what Jess read in them, and the files themselves (features §5b, tech §2.9)."""

from http import HTTPStatus
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter
from starlette.responses import FileResponse

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.items import REFUSED
from jess.api.written import Written
from jess.commands.going_through.starting import go_through
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.sources.deleting import DeleteSource
from jess.commands.sources.files import SourceFiles
from jess.commands.sources.queueing import try_now
from jess.commands.sources.views import (
    Position,
    SourceText,
    SourceView,
    get_source,
    list_sources,
    read_source,
)

router = APIRouter(prefix="/sources", tags=["sources"])
ANY_TYPE = "application/octet-stream"
FILE: dict[int | str, dict[str, Any]] = {
    HTTPStatus.OK: {"content": {ANY_TYPE: {"schema": {"type": "string", "format": "binary"}}}}
}
# Someone else's file: saved, never opened as a page of Jess's own address, whatever is in it or its name says
_FILE_HEADERS = {
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; sandbox",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def to_save(path: Path, name: str) -> FileResponse:
    disposition = f"attachment; filename*=UTF-8''{quote(name, safe='')}"
    return FileResponse(path, media_type=ANY_TYPE, headers=_FILE_HEADERS | {"Content-Disposition": disposition})


class FileMissingError(CommandError):
    status = HTTPStatus.NOT_FOUND
    code = "file_missing"

    def __init__(self) -> None:
        super().__init__("This file isn't on the server")


@router.get("")
@unlogged
async def get_sources(session: Session, before: UUID | None = None) -> list[SourceView]:
    """The files you added, the newest first, 200 at most. `before`: those added before this one."""
    return await list_sources(session, before)


@router.get("/{source_id}", responses=REFUSED)
@unlogged
async def get_one(session: Session, source_id: UUID, position: Position = 0) -> SourceText:
    """A source with its text, 100 passages from this position."""
    return await read_source(session, source_id, position)


@router.get(
    "/{source_id}/file",
    response_class=FileResponse,
    responses=REFUSED | FILE,
)
@unlogged
async def download(session: Session, source_id: UUID) -> FileResponse:
    """The file as you added it, to save. Refused with 404 `file_missing` when it is gone."""
    source = await get_source(session, source_id)
    path = SourceFiles.configured().path(source.sha256 or "")
    if not path.is_file():
        raise FileMissingError
    return to_save(path, source.name)


@router.post("/{source_id}/try", responses=REFUSED)
@unlogged
async def try_again(session: Session, source_id: UUID) -> Written[SourceView]:
    """Read it now. Refused with 409 `nothing_to_try` unless that failed."""
    return Written(change_set_id=None, value=await try_now(session, source_id))


@router.post("/{source_id}/go-through", responses=REFUSED)
@unlogged
async def start_going_through(session: Session, source_id: UUID) -> Written[SourceText]:
    """
    Go through it now, or again: a document once it was, only if that failed; a thread for its new emails.

    What is found comes on the card of its capture. Refused with 409 `not_ready` before its text is read.
    """
    await go_through(session, source_id)
    return Written(change_set_id=None, value=await read_source(session, source_id))


@router.delete("/{source_id}", responses=REFUSED)
async def delete(session: Session, source_id: UUID) -> Written[None]:
    """For good, with its file and what Jess read in it."""
    return Written.of(await execute(session, DeleteSource(source_id=source_id), actor=Actor.YOU))
