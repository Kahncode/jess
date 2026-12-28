"""`/api/imports`: what you bring from elsewhere, sent in pieces to a chat, and each thing in it (tech §4.8)."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, Request
from starlette.responses import FileResponse

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.items import REFUSED
from jess.api.sources import ANY_TYPE, FILE, to_save
from jess.api.written import Written
from jess.commands.imports.adding import NewImport, Received, receive, start_import
from jess.commands.imports.content import PieceContent, piece_file, read_piece
from jess.commands.imports.deleting import ask_to_delete
from jess.commands.imports.views import (
    FileView,
    ImportView,
    PieceView,
    SecretPlace,
    list_files,
    list_imports,
    list_pieces,
    list_secrets,
    read_import,
)

router = APIRouter(prefix="/imports", tags=["imports"])
_PIECE_BODY: dict[str, Any] = {
    "requestBody": {"required": True, "content": {ANY_TYPE: {"schema": {"type": "string", "format": "binary"}}}}
}


@router.post("", responses=REFUSED)
@unlogged
async def start(session: Session, body: NewImport) -> Written[ImportView]:
    """
    Say what you add to which chat: an archive, or loose files, in the order they are numbered, from 1.

    Then send each with `PUT …/files/{number}`. Refused with 413 `too_large` over 1 GB in all.
    """
    return Written(change_set_id=None, value=await read_import(session, await start_import(session, body)))


@router.put("/{import_id}/files/{number}", responses=REFUSED, openapi_extra=_PIECE_BODY)
@unlogged
async def send_piece(
    request: Request, session: Session, import_id: UUID, number: int, offset: Annotated[int, Query(ge=0)]
) -> Written[Received]:
    """
    The next bytes of a file, from `offset`, as the body: 64 MB at most. With the last ones, Jess reads it all.

    Refused with 409 `wrong_offset` when the file stops elsewhere: go on from `received`.
    """
    value = await receive(session, import_id, number, offset, await request.body())
    return Written(change_set_id=None, value=value)


@router.get("")
@unlogged
async def get_imports(session: Session, chat_id: UUID | None = None) -> list[ImportView]:
    """The newest first, 200 at most. `chat_id`: those of this chat."""
    return await list_imports(session, chat_id)


@router.get("/{import_id}", responses=REFUSED)
@unlogged
async def get_one(session: Session, import_id: UUID) -> ImportView:
    return await read_import(session, import_id)


@router.get("/{import_id}/files", responses=REFUSED)
@unlogged
async def get_files(session: Session, import_id: UUID) -> list[FileView]:
    """The files you add, and how much of each is there: an upload that was cut goes on from it."""
    return await list_files(session, import_id)


@router.get("/{import_id}/pieces", responses=REFUSED)
@unlogged
async def get_pieces(session: Session, import_id: UUID, after: UUID | None = None) -> list[PieceView]:
    """Each thing in it, 200 at a time: those `after` this one."""
    return await list_pieces(session, import_id, after)


@router.get("/{import_id}/secrets", responses=REFUSED)
@unlogged
async def get_secrets(session: Session, import_id: UUID) -> list[SecretPlace]:
    """Where a key or a password was taken out, never the value."""
    return await list_secrets(session, import_id)


@router.get("/{import_id}/pieces/{piece_id}", responses=REFUSED)
@unlogged
async def get_piece(session: Session, import_id: UUID, piece_id: UUID) -> PieceContent:
    """
    What it says, without its keys and passwords.

    Refused with 409 `only_secrets`, and once the dump is gone with 404 `dump_deleted` or `file_missing`.
    """
    return await read_piece(session, import_id, piece_id)


@router.get("/{import_id}/pieces/{piece_id}/file", response_class=FileResponse, responses=REFUSED | FILE)
@unlogged
async def download(session: Session, import_id: UUID, piece_id: UUID) -> FileResponse:
    """The file as you added it, to save. Refused as its text is, and with 409 `text_only` when it holds a key."""
    path, name = await piece_file(session, import_id, piece_id)
    return to_save(path, name)


@router.delete("/{import_id}/dump", responses=REFUSED)
async def delete_dump(session: Session, import_id: UUID) -> Written[ImportView]:
    """The files at once, for good. What became of each piece stays."""
    await ask_to_delete(session, import_id)
    return Written(change_set_id=None, value=await read_import(session, import_id))
