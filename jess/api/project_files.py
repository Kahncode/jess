"""
`/api/project-files`: the files of a project, each with every version kept (features §15, tech §4.9).

A file comes as the body of its request, of any size, and is streamed both ways. Each change names the version it
started from, `from_version`, and is refused with 409 `old_version` once the file has a newer one.
"""

from collections.abc import AsyncIterator
from http import HTTPStatus
from typing import Annotated, Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.items import REFUSED, run
from jess.api.sources import ANY_TYPE, FILE, FILE_HEADERS
from jess.api.uploads import takes_file, uploaded
from jess.api.written import Written
from jess.commands.project_files.choosing import ChoosePlace, chosen_place
from jess.commands.project_files.commands import (
    BringBackVersion,
    RemoveProjectFile,
    RenameProjectFile,
    SaveProjectFile,
)
from jess.commands.project_files.moving import MovedFiles, MoveProjectFiles
from jess.commands.project_files.places import JESS, PLACES, Made, PlaceName
from jess.commands.project_files.pointing import pointed_to
from jess.commands.project_files.reading import (
    ProjectFilesView,
    ProjectFileView,
    VersionView,
    list_project_files,
    list_versions,
    open_project_file,
    suggested,
)
from jess.commands.project_files.rows import find_row
from jess.data_files import OpenFile
from shared.drive_contract import FileId

router = APIRouter(prefix="/project-files", tags=["project files"])
_PIECE = 1024 * 1024
_SAVED: dict[int | str, dict[str, Any]] = REFUSED | {
    HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "`bad_path`: no file of a project can be called that"},
    HTTPStatus.INSUFFICIENT_STORAGE: {"description": "`disk_full`: nothing was saved, the last version is whole"},
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "`files_unavailable`: nothing changed"},
}
_BODY = {"requestBody": {"required": True, "content": {ANY_TYPE: {"schema": {"type": "string", "format": "binary"}}}}}
Typed = Annotated[bool, Query(description="You wrote this text in Jess: the words are your own, not someone else's")]


class SpacePlace(BaseModel):
    # Where the files of its projects go, unless one has a choice of its own
    place: str
    # Null: you chose none, so in Jess
    chosen: str | None
    places: list[str]
    # A place worth choosing, while you chose none: your Drive, once Jess may keep files there
    suggested: str | None


class FileRenamed(BaseModel):
    path: str
    from_version: str


class VersionBroughtBack(BaseModel):
    version: str
    from_version: str


class FilePlaceChosen(BaseModel):
    """Of a space or of a project: one of the two."""

    space_id: UUID | None = None
    project_id: UUID | None = None
    # Null: a project follows its space
    place: PlaceName | None


class FolderChosen(BaseModel):
    """The folder in an account's Drive that a project keeps its files in."""

    project_id: UUID
    connection_id: UUID
    # Its id at Google, as its link has it. Null: Jess makes one
    folder: FileId | None


class FilesToMove(BaseModel):
    project_id: UUID
    to: PlaceName


@router.get("", responses=REFUSED)
@unlogged
async def get_files(session: Session, project_id: UUID) -> ProjectFilesView:
    """The files of a project, by their paths, and where its new ones go."""
    return await list_project_files(session, project_id)


@router.post("", responses=_SAVED, openapi_extra=_BODY)
@takes_file
@unlogged
async def add_file(
    request: Request, session: Session, project_id: UUID, path: str, *, typed: Typed = False
) -> Written[ProjectFileView]:
    """A new file, its content as the body. Refused with 409 `path_taken` when there is one of that path."""
    made = Made("you", untrusted=not typed)
    new = SaveProjectFile(project_id=project_id, path=path, from_version=None, content=uploaded(request), made=made)
    return await run(session, new)


@router.get("/place", responses=REFUSED)
async def get_place(session: Session, space_id: UUID) -> SpacePlace:
    """Where the projects of a space keep their files."""
    chosen = await chosen_place(session, space_id=space_id)
    return SpacePlace(
        place=chosen or JESS, chosen=chosen, places=list(PLACES), suggested=await suggested(session, chosen)
    )


@router.put("/place", responses=REFUSED)
async def choose_place(session: Session, body: FilePlaceChosen) -> Written[None]:
    """Where the new files of a space or a project go. What there is stays where it is until you move it."""
    return await run(session, ChoosePlace(**body.model_dump()))


@router.put("/folder", responses=_SAVED)
async def choose_folder(session: Session, body: FolderChosen) -> Written[None]:
    """
    A folder you have already, or one Jess makes. The project keeps its new files there from now on.

    Refused with 409 `move_first` while it has files in another one, and 503 `drive_not_allowed` without the
    permission, which it names.
    """
    return await run(session, await pointed_to(session, body.project_id, body.connection_id, body.folder))


@router.post("/move", responses=_SAVED)
async def move_files(session: Session, body: FilesToMove) -> Written[MovedFiles]:
    """Every file of the project to this place, which it keeps from now on, and what can't be moved there, with why."""
    return await run(session, MoveProjectFiles(project_id=body.project_id, to=body.to))


@router.get("/{file_id}/content", response_class=StreamingResponse, responses=REFUSED | FILE)
@unlogged
async def download(session: Session, file_id: UUID, version: str | None = None) -> StreamingResponse:
    """The file, to save, or an earlier version of it."""
    row = await find_row(session, file_id)
    held = await open_project_file(session, row, version)
    disposition = f"attachment; filename*=UTF-8''{quote(row.path.rpartition('/')[2], safe='')}"
    headers = FILE_HEADERS | {"Content-Disposition": disposition, "Content-Length": str(held.size)}
    closing = BackgroundTask(held.file.close)
    return StreamingResponse(_pieces(held), media_type=ANY_TYPE, headers=headers, background=closing)


async def _pieces(held: OpenFile) -> AsyncIterator[bytes]:
    with held.file:
        while piece := await run_in_threadpool(held.file.read, _PIECE):
            yield piece


@router.put("/{file_id}/content", responses=_SAVED, openapi_extra=_BODY)
@takes_file
@unlogged
async def save_version(
    request: Request, session: Session, file_id: UUID, from_version: str, *, typed: Typed = False
) -> Written[ProjectFileView]:
    """A new version, its content as the body."""
    row = await find_row(session, file_id)
    # What you wrote in a text that holds someone else's words leaves those in it
    made = Made("you", untrusted=row.untrusted or not typed)
    content = uploaded(request)
    saved = SaveProjectFile(
        project_id=row.project_id, path=row.path, from_version=from_version, content=content, made=made
    )
    return await run(session, saved)


@router.get("/{file_id}/versions", responses=REFUSED)
@unlogged
async def get_versions(session: Session, file_id: UUID) -> list[VersionView]:
    """Every version, the newest first, those from before it was renamed too."""
    return await list_versions(session, file_id)


@router.post("/{file_id}/bring-back", responses=_SAVED)
async def bring_back(session: Session, file_id: UUID, body: VersionBroughtBack) -> Written[ProjectFileView]:
    """An earlier version, as a new one."""
    return await run(session, BringBackVersion(file_id=file_id, **body.model_dump()))


@router.patch("/{file_id}", responses=_SAVED)
@unlogged
async def rename(session: Session, file_id: UUID, body: FileRenamed) -> Written[ProjectFileView]:
    """Another path in the same project. Refused with 409 `path_taken`."""
    return await run(session, RenameProjectFile(file_id=file_id, **body.model_dump()))


@router.delete("/{file_id}", responses=REFUSED)
async def remove(session: Session, file_id: UUID, from_version: str) -> Written[None]:
    """Its versions stay in the history: an undo brings it back."""
    return await run(session, RemoveProjectFile(file_id=file_id, from_version=from_version))
