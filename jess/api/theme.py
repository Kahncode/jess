"""
`/api/theme`: the user's theme (features §23, tech §1.19).

Upload and remove files of the draft, Keep it as the live theme, and serve both folders' files to a signed-in session.

A file is served as its own type, never sniffed, and never as a page: should a browser open one, it runs nothing. The
page's content security policy stays as it is, so a theme loads nothing from another server.
"""

import asyncio
from datetime import datetime
from http import HTTPStatus
from typing import Annotated, Any

from fastapi import APIRouter, Path, Request
from pydantic import BaseModel
from starlette.responses import FileResponse

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, Executed, execute
from jess.commands.layer import record_entry
from jess.commands.settings import KeepTheme
from jess.theme import FILE_LIMIT, TOTAL_LIMIT, Folder, ThemeFolder, media_type
from jess.theme_json import ThemeJson

router = APIRouter(prefix="/theme", tags=["theme"])

# One change to the theme's folder at a time: an upload never lands in the middle of a Keep's copy
_changing = asyncio.Lock()
# A file of the theme is a style, a font or an image: opened as a document, it is sandboxed and loads nothing
_FILE_HEADERS = {
    "Cache-Control": "private, no-cache",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; sandbox",
}
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such file"},
    HTTPStatus.CONFLICT: {"description": "theme.json uses the file"},
    HTTPStatus.REQUEST_ENTITY_TOO_LARGE: {"description": "Over a limit"},
    HTTPStatus.UNSUPPORTED_MEDIA_TYPE: {"description": "Not CSS, a font or an image"},
    HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "Not a plain file name, or a theme.json that doesn't hold"},
}
_BINARY_BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
    }
}
FileName = Annotated[str, Path(max_length=100)]


class ThemeFileView(BaseModel):
    name: str
    size: int


class KeptView(BaseModel):
    kept_at: datetime
    files: list[ThemeFileView]
    # Its theme.json as it can be used: the assistant's name, logo and icon, each None for Jess's own
    theme_json: ThemeJson


class ThemeView(BaseModel):
    """The draft's files, the live theme if one was kept, and the limits an upload must keep to."""

    draft: list[ThemeFileView]
    draft_theme_json: ThemeJson
    live: KeptView | None
    file_limit: int = FILE_LIMIT
    total_limit: int = TOTAL_LIMIT


def _folder(request: Request) -> ThemeFolder:
    return ThemeFolder.under(request.app.state.settings.data.root)


def _view(folder: ThemeFolder) -> ThemeView:
    kept = folder.kept()
    return ThemeView(
        draft=[ThemeFileView(name=file.name, size=file.size) for file in folder.files("draft")],
        draft_theme_json=folder.theme_json("draft"),
        live=None
        if kept is None
        else KeptView(
            kept_at=kept.kept_at,
            files=[ThemeFileView(name=f.name, size=f.size) for f in kept.files],
            theme_json=folder.theme_json("live"),
        ),
    )


@router.get("")
async def get_theme(request: Request) -> ThemeView:
    return await asyncio.to_thread(_view, _folder(request))


@router.get("/{folder}/{name}", response_class=FileResponse, responses=_REFUSED)
async def get_theme_file(request: Request, folder: Folder, name: FileName) -> FileResponse:
    path = await asyncio.to_thread(_folder(request).path, folder, name)
    return FileResponse(path, media_type=media_type(name), headers=_FILE_HEADERS)


@router.put("/draft/{name}", responses=_REFUSED, openapi_extra=_BINARY_BODY)
async def add_theme_file(request: Request, name: FileName) -> ThemeView:
    """Add a file to the draft, or replace the one of that name. The body is the file, as it is."""
    folder, content = _folder(request), await request.body()
    async with _changing:
        await asyncio.to_thread(folder.add, name, content)
    return await asyncio.to_thread(_view, folder)


@router.delete("/draft/{name}", responses=_REFUSED)
async def remove_theme_file(request: Request, name: FileName) -> ThemeView:
    folder = _folder(request)
    async with _changing:
        await asyncio.to_thread(folder.remove, name)
    return await asyncio.to_thread(_view, folder)


@router.post(
    "/keep",
    responses={
        HTTPStatus.CONFLICT: {"description": "The draft has no theme.css"},
        HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "Its theme.json doesn't hold"},
    },
)
async def keep_theme(request: Request, session: Session) -> Written[ThemeView]:
    """Make the draft the live theme, in one step, and turn the theme on. A failure leaves the old theme live."""
    folder = _folder(request)
    async with _changing:
        await asyncio.to_thread(folder.keep)
    done = await execute(session, KeepTheme(), actor=Actor.YOU)
    view = await asyncio.to_thread(_view, folder)
    if done.change_set_id is None:
        # The theme was on already: Activity still shows the Keep, which undo can't take back (files aren't settings)
        summary = "Kept your theme"
        return Written.of(Executed(await record_entry(session, actor=Actor.YOU, summary=summary), view, summary))
    return Written.of(Executed(done.change_set_id, view, done.summary))
