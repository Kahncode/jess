"""Projects that keep their files in the Drive of a connected Google account (tech §4.9)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import text

from jess.commands import Actor, execute
from jess.commands.items.common import Preset
from jess.commands.project_files.choosing import ChoosePlace
from jess.commands.project_files.commands import SaveProjectFile, staged
from jess.commands.project_files.places import DRIVE, Made
from jess.commands.project_files.reading import ProjectFileView
from jess.db.database import Database
from jess.settings import JessSettings
from tests.conftest import write_headers
from tests.connected_jess import ConnectedJess, connected_jess
from tests.fake_google.drive_api import FakeDrive
from tests.fake_google.synced import Item
from tests.items import item

ACCOUNT = "1001"


@dataclass
class DrivePlace:
    jess: ConnectedJess
    database: Database
    user: UUID
    connection: str

    @property
    def drive(self) -> FakeDrive:
        return self.jess.google.accounts[ACCOUNT].drive

    def named(self, name: str) -> Item:
        """The file or folder of this name that isn't in the trash."""
        (found,) = [each for each in self.drive.files.values() if each["name"] == name and not each["trashed"]]
        return found

    async def project(self, title: str) -> UUID:
        async with self.database.transaction(user_id=self.user) as session:
            return (await item(session, title, space_id=self.jess.space, preset=Preset.PROJECT)).id

    async def in_drive(self, title: str) -> UUID:
        """A project that keeps its files there."""
        project = await self.project(title)
        async with self.database.transaction(user_id=self.user) as session:
            await execute(session, ChoosePlace(project_id=project, place=DRIVE), actor=Actor.YOU)
        return project

    async def add(self, project: UUID, path: str, content: bytes, **made: Any) -> ProjectFileView:  # noqa: ANN401
        return await self.save(project, path, content, None, **made)

    async def save(self, project: UUID, path: str, content: bytes, was: str | None, **made: Any) -> ProjectFileView:  # noqa: ANN401
        async with self.database.transaction(user_id=self.user) as session:
            new = SaveProjectFile(
                project_id=project,
                path=path,
                from_version=was,
                content=await staged(session, content),
                made=Made(**({"by": "jess", "untrusted": False} | made)),
            )
            return (await execute(session, new, actor=Actor.YOU)).value

    async def let_see(self, **choice: Any) -> None:  # noqa: ANN401
        """In Settings, then at Google."""
        chosen = await self.jess.api.put(
            f"/api/connections/{self.connection}/drive", headers=write_headers(), json=choice
        )
        assert chosen.status_code == 200, chosen.text
        await self.jess.sign_in(self.connection, ACCOUNT)

    async def rows(self, query: str, **given: Any) -> list[Any]:  # noqa: ANN401
        async with self.database.transaction(user_id=self.user) as session:
            return list((await session.execute(text(query), given)).scalars())


@asynccontextmanager
async def drive_place(
    settings: JessSettings, database: Database, user_id: UUID, folder: Path
) -> AsyncIterator[DrivePlace]:
    async with connected_jess(settings, database, user_id, folder) as jess:
        connection = await jess.add()
        await jess.sign_in(connection, ACCOUNT)
        database.through = jess.secrets
        yield DrivePlace(jess, database, user_id, connection)
