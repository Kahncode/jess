"""Pointing a project to a folder in Drive (features §15): one of yours, among those you let Jess see, or one it makes."""

from typing import Self
from uuid import UUID

from sqlalchemy import Exists, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.views import read_row
from jess.commands.items.common import Preset
from jess.commands.items.create import example_item
from jess.commands.layer import Command, CommandError, Done, NotFoundError
from jess.commands.project_files.choosing import choose
from jess.commands.project_files.drive_account import (
    ProjectDrive,
    forget_folder,
    keep_folder,
    make_project_folder,
    open_account,
)
from jess.commands.project_files.places import DRIVE
from jess.commands.project_files.rows import lock_files
from jess.db.project_drive_models import DriveFolder
from jess.db.project_file_models import ProjectFile


class MoveFirstError(CommandError):
    code = "move_first"

    def __init__(self) -> None:
        super().__init__(
            "This project has files in another folder of Drive: move them to Jess first, or they'd be left"
        )


class FolderTakenError(CommandError):
    code = "folder_taken"

    def __init__(self) -> None:
        super().__init__("Another project keeps its files in this folder")


class NoSuchFolderError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("There is no such folder, or it isn't among what you let me see in Drive")


class PointToFolder(Command[None]):
    """The project keeps its files in this folder. `pointed_to` made sure of it: nothing at Google is asked here."""

    command = "project_files.point"
    # What was made in Drive stays there: point it to another folder
    final = True
    project_id: UUID
    account_id: str
    folder_id: str
    yours: bool

    async def apply(self, session: AsyncSession) -> Done[None]:
        of_project = await lock_files(session, self.project_id)
        await forget_folder(session, self.project_id)
        await keep_folder(session, self.project_id, self.account_id, self.folder_id, yours=self.yours)
        await choose(session, DRIVE, project_id=self.project_id)
        whose = "a folder of yours in Drive" if self.yours else "a folder of its own in Drive"
        return Done(f'"{of_project.title}" keeps its files in {whose}', None, space_id=of_project.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        home = await example_item(session, "Repaint the hull", preset=Preset.PROJECT)
        return cls(project_id=home.id, account_id="1001", folder_id="folder-1", yours=True)


async def pointed_to(session: AsyncSession, project_id: UUID, connection_id: UUID, folder: str | None) -> PointToFolder:
    """The command, once the folder was looked at, or made when there is none."""
    await lock_files(session, project_id)
    account = await read_row(session, connection_id)
    there = ProjectFile.project_id == project_id, ProjectFile.place == DRIVE
    if await _any(session, exists().where(*there)):
        raise MoveFirstError
    account_id = account.account_id or ""
    files = await open_account(session, account, yours=folder is not None)
    drive = ProjectDrive(files, account, folder, yours=folder is not None)
    if folder is None:
        with drive.said():
            made = await make_project_folder(session, project_id, drive)
        return PointToFolder(project_id=project_id, account_id=account_id, folder_id=made, yours=False)
    if await _any(session, exists().where(DriveFolder.folder_id == folder, DriveFolder.project_id != project_id)):
        raise FolderTakenError
    with drive.said():
        if await files.inside(folder) is None:
            raise NoSuchFolderError
    return PointToFolder(project_id=project_id, account_id=account_id, folder_id=folder, yours=True)


async def _any(session: AsyncSession, query: Exists) -> bool:
    return (await session.execute(select(query))).scalar_one()
