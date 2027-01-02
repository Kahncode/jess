"""A project's files as the API and the tools show them, and opening one."""

from datetime import datetime
from typing import Literal, Self, cast
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.project_files.choosing import chosen_place, place_for
from jess.commands.project_files.places import PLACES, place_of
from jess.commands.project_files.rows import find_row, project, rows_of
from jess.data_files import OpenFile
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


class ProjectFilesView(BaseModel):
    # Where new ones go
    place: str
    # Its own choice; null: its space's
    chosen: str | None
    # Every place there is
    places: list[str]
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
    return ProjectFilesView(
        place=await place_for(session, of_project),
        chosen=await chosen_place(session, project_id=project_id),
        places=list(PLACES),
        files=[ProjectFileView.of(each) for each in await rows_of(session, project_id)],
    )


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
