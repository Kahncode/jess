"""A project's files as the API and the tools show them, and opening one."""

from datetime import datetime
from typing import Literal, Self, cast
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.project_files.choosing import chosen_place, place_for
from jess.commands.project_files.drive_account import accounts, allows_drive
from jess.commands.project_files.places import DRIVE, PLACES, place_of
from jess.commands.project_files.rows import find_row, project, rows_of
from jess.data_files import OpenFile
from jess.db.project_drive_models import DriveFolder
from jess.db.project_file_models import ProjectFile

type MadeBy = Literal["you", "jess"]


class ProjectFileView(BaseModel):
    id: UUID
    project_id: UUID
    place: str
    path: str
    # What the next change starts from
    version: str
    size_bytes: int
    # That version
    made_by: MadeBy
    # Someone else's words may be in it
    untrusted: bool
    created_at: datetime
    changed_at: datetime

    @classmethod
    def of(cls, row: ProjectFile) -> Self:
        return cls.model_validate(row, from_attributes=True)


class DriveFolderView(BaseModel):
    """The folder in Drive of a project."""

    link: str
    # You had it: Jess didn't make it
    yours: bool


class ProjectFilesView(BaseModel):
    # Where new ones go
    place: str
    # Its own choice; null: its space's
    chosen: str | None
    # Every place there is
    places: list[str]
    # A place worth choosing, while neither you nor its space chose: your Drive, once Jess may keep files there
    suggested: str | None
    # In Drive. Null: there is none yet
    folder: DriveFolderView | None
    files: list[ProjectFileView]


class VersionView(BaseModel):
    id: str
    at: datetime
    made_by: MadeBy
    untrusted: bool
    # What was done: "save plan.md"
    summary: str
    current: bool


async def list_project_files(session: AsyncSession, project_id: UUID) -> ProjectFilesView:
    of_project = await project(session, project_id)
    chosen = await chosen_place(session, project_id=project_id)
    in_drive = select(DriveFolder).where(DriveFolder.project_id == project_id)
    folder = (await session.execute(in_drive)).scalar_one_or_none()
    link = None if folder is None else f"https://drive.google.com/drive/folders/{folder.folder_id}"
    return ProjectFilesView(
        place=await place_for(session, of_project),
        chosen=chosen,
        suggested=await suggested(session, chosen or await chosen_place(session, space_id=of_project.space_id)),
        folder=DriveFolderView(link=link, yours=folder.yours) if folder and link else None,
        places=list(PLACES),
        files=[ProjectFileView.of(each) for each in await rows_of(session, project_id)],
    )


async def suggested(session: AsyncSession, chosen: str | None) -> str | None:
    """Your Drive, when it is connected and you didn't choose (D221)."""
    return DRIVE if chosen is None and any(allows_drive(each) for each in await accounts(session)) else None


async def list_versions(session: AsyncSession, file_id: UUID) -> list[VersionView]:
    row = await find_row(session, file_id)
    return [
        VersionView(
            id=each.id,
            at=each.at,
            made_by=cast("MadeBy", each.made.by),
            untrusted=each.made.untrusted,
            summary=each.summary,
            current=each.id == row.version,
        )
        for each in await place_of(session, row.place).versions(row.project_id, row.path)
    ]


async def open_project_file(session: AsyncSession, row: ProjectFile, version: str | None = None) -> OpenFile:
    """
    The version its row names, or this one. The caller closes it.

    Never the file as it is in its place: one just changed there is a version whose words the row says nothing of.
    """
    return await place_of(session, row.place).read(row.project_id, row.path, version or row.version)
