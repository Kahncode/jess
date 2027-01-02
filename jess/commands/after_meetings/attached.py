"""
The notes attached to a meeting's event (tech §5.1), in the Drive of an account whose calendar has it. Only linked.

A file is one of its notes when it changed since the meeting began, which an agenda didn't, and a reader says so of its
first lines: slides may have changed too. Of a summary and a transcript, the longer is taken.
"""

from collections.abc import Sequence
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.after_meetings.found import Looked, Notes
from jess.commands.after_meetings.meetings import Meeting
from jess.commands.connections.views import read_row
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.beside import FoundIn
from jess.commands.drive.finding import answered, open_drive
from jess.commands.drive.reading import CantReadFileError, parts_of
from jess.commands.drive.views import FileRef
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun
from jess.db.connection_models import Connection
from jess.db.plain import plain
from jess.db.user import require_user
from jess.providers.files import FilesProvider, OfEvent, StoredFile
from jess.settings import get_settings
from shared.drive_contract import DriveSees

_MOST = 5
# Of each, what tells whether it is notes
_SHOWN = 3_000


class _Picked(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The numbers of the files that are notes or a transcript of the meeting
    notes: list[int] = []


async def drives_with_notes(session: AsyncSession) -> set[UUID]:
    """The accounts where you let Jess see more than the files it makes."""
    query = select(Connection.id).where(Connection.drive_sees != DriveSees.MADE)
    return set((await session.execute(query)).scalars())


async def look_attached(held: HeldRun, connection_id: UUID, event: OfEvent, meeting: Meeting) -> Looked:
    """Raises a `CommandError` when the Drive doesn't answer."""

    async def attached(files: FilesProvider) -> list[StoredFile]:
        ids = (await files.attached_to(event))[:_MOST]
        seen = [await files.find(each, event) for each in ids]
        return [each for each in seen if each is not None and not each.is_folder]

    there = await answered(attached, await open_drive(held, connection_id))
    changed = [each for each in there if each.modified_at is not None and each.modified_at >= meeting.starts_at]
    found: list[tuple[StoredFile, str]] = []
    for each in changed:
        try:
            _, parts = await parts_of(held, FileRef(connection_id=connection_id, file_id=each.external_id), event)
        except CantReadFileError:
            continue
        if text := plain("\n\n".join(text for _, text in parts)).strip():
            found.append((each, text))
    picked = await _pick(held, connection_id, found, meeting) if found else []
    if not picked:
        return Looked()
    file, text = max(picked, key=lambda each: len(each[1]))
    async with held.record.transaction() as session:
        space_id = (await read_row(session, connection_id)).space_id
    return Looked(Notes(connection_id, file.external_id, file.name, file.link, space_id, text, copied=False))


async def _pick(
    held: HeldRun, connection_id: UUID, files: list[tuple[StoredFile, str]], meeting: Meeting
) -> list[tuple[StoredFile, str]]:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.outside.reader import Material, read_several  # noqa: PLC0415
    from jess.tools.loaded import Loaded, record_sources  # noqa: PLC0415 - tools use the commands

    refs = [FileRef(connection_id=connection_id, file_id=each.external_id) for each, _ in files]
    async with held.record.transaction() as session:
        await record_sources(session, held.id, Loaded(events={meeting.event_id}, files=set(refs), untrusted=True))
        user_id, name = await require_user(session), await assistant_name(session, get_settings().data.root)
    model = await ModelCalls(held.record.database, held.client).model(user_id, Purpose(Role.CLASSIFIER, run_id=held.id))
    # Each is found somewhere of its own, or the check of one would stand for another of the same name
    materials = [
        Material(
            FoundIn(place="tool", name=f"{file.name} ({at})" if at else file.name),
            "A file",
            f"Name: {file.name}\n\n{text[:_SHOWN]}",
        )
        for at, (file, text) in enumerate(files)
    ]
    here = meeting.starts_at.astimezone(meeting.zone)

    def problem(said: _Picked, numbers: Sequence[int]) -> str | None:
        return None if set(said.notes) <= set(numbers) else f"`notes` has only numbers you were given: {numbers}"

    said, _ = await read_several(
        held,
        model,
        prompt("pick-meeting-notes", name),
        materials,
        _Picked,
        beside=f"The meeting was on {here:%A %Y-%m-%d} at {here:%H:%M}.",
        problem=problem,
    )
    return [files[at] for at in said.notes] if said else []
