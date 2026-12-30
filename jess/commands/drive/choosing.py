"""What Jess sees in an account's Drive (features §18b, D184): your choice, before the first sign-in or any time after."""

from typing import Self
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.commands import AddConnection
from jess.commands.connections.views import drive_choice, read_row
from jess.commands.layer import Actor, Command, Done, execute
from jess.db.connection_models import Connection
from shared.drive_contract import DriveChoice, DriveSees

_SAID = {
    DriveSees.MADE: "Only the files I make",
    DriveSees.MEET: "The files I make and the notes from Google Meet",
    DriveSees.FOLDERS: "The folders you picked",
    DriveSees.ALL: "All of it",
}


class ChooseDrive(Command[None]):
    """More works once you signed in for it; less is so at once: `opening.tell` passes it on before this is committed."""

    command = "connections.choose_drive"
    connection_id: UUID
    choice: DriveChoice

    async def apply(self, session: AsyncSession) -> Done[None]:
        connection = await read_row(session, self.connection_id, lock=True)
        choice = self.choice.model_copy(update={"folders": tuple(dict.fromkeys(self.choice.folders))})
        if drive_choice(connection) != choice:
            values = {
                "drive_sees": choice.sees.value,
                "drive_write": choice.write,
                "drive_folders": list(choice.folders),
            }
            await session.execute(update(Connection).where(Connection.id == connection.id).values(**values))
        files = ", to file things too" if choice.write else ""
        summary = f"What I see in the Drive of {connection.name}: {_SAID[choice.sees].lower()}{files}"
        return Done(summary, None, space_id=connection.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        added = await execute(session, await AddConnection.example(session), actor=Actor.YOU)
        choice = DriveChoice(sees=DriveSees.FOLDERS, write=True, folders=("folder-1",))
        return cls(connection_id=added.value, choice=choice)
