"""The parts of an import as the API shows them (features §4b)."""

from collections.abc import Sequence
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.importing.becoming import (
    BECOMES,
    AnyBecomes,
    KeptOption,
    NoteBecomes,
    Outcome,
    PartKind,
    TaskBecomes,
)
from jess.commands.importing.columns import Columns
from jess.commands.importing.keeping_notes import page_for
from jess.commands.importing.making import STATE, MakingState, makings_of
from jess.commands.importing.moving import parts_of
from jess.commands.importing.proposing import get_part, paths_of, pieces_of, questions_of, things_of
from jess.commands.imports.views import get_import
from jess.db.brain_models import BrainPage
from jess.db.import_models import ImportPiece
from jess.db.import_part_models import ImportPart, ImportThing
from jess.db.models import Item


class ImportPartView(BaseModel):
    id: UUID
    import_id: UUID
    kind: PartKind
    # In someone else's words
    title: str
    # `waiting` for its turn. `prepared`: its card waits for room
    state: Literal["waiting", "preparing", "prepared", "asked"]
    pieces: int
    # Of its last try, when it failed
    failure: str | None
    why: str | None
    answer: Literal["kept", "skipped"] | None
    answered_at: datetime | None


class ImportedTaskNow(BaseModel):
    """The task it is already, as it is now in Jess."""

    id: UUID
    title: str
    notes: str
    due: date | None
    priority: str | None
    status: str


class ImportThingView(BaseModel):
    id: UUID
    # Where it is in the dump
    paths: list[str]
    # None: nothing was made of it
    becomes: AnyBecomes | None
    # Of a script or a skill you kept: how far its writing is, and why one couldn't be made
    making: MakingState | None
    missing: str | None
    there: ImportedTaskNow | None
    # Of a note: the page of the brain it is added to. None: it becomes a new one
    page: str | None
    why: str
    outcome: Outcome


class ImportQuestionView(BaseModel):
    id: UUID
    title: str
    options: list[str]
    # The number of the one you picked, from 0
    answer: int | None


class ColumnRead(BaseModel):
    """What a column of the table it comes from was read as."""

    column: str
    read_as: Literal[
        "title", "notes", "due", "repeats", "priority", "labels", "project", "steps", "step_of", "status", "done_on"
    ]


class ImportPartDetail(ImportPartView):
    # Of the rows of a table; none for files, which are read as they are
    columns: list[ColumnRead]
    things: list[ImportThingView]
    questions: list[ImportQuestionView]


async def list_parts(session: AsyncSession, import_id: UUID) -> list[ImportPartView]:
    """In the order they are gone through."""
    await get_import(session, import_id)
    query = select(ImportPiece.part_id, func.count()).where(ImportPiece.import_id == import_id)
    counts = {each[0]: each[1] for each in await session.execute(query.group_by(ImportPiece.part_id))}
    # Of one gone through, what its card is about: a file may be on several
    each_one = select(ImportThing.part_id, func.unnest(ImportThing.piece_ids).label("piece_id")).join(ImportPart)
    shown = each_one.where(ImportPart.import_id == import_id).distinct().subquery()
    query = select(shown.c.part_id, func.count()).group_by(shown.c.part_id)
    counts |= {each[0]: each[1] for each in await session.execute(query)}
    return [_part(each, counts.get(each.id, 0)) for each in await parts_of(session, import_id)]


def _part(part: ImportPart, pieces: int) -> ImportPartView:
    names = ("id", "import_id", "kind", "title", "state", "failure", "why", "answer", "answered_at")
    return ImportPartView.model_validate({name: getattr(part, name) for name in names} | {"pieces": pieces})


async def read_part(session: AsyncSession, part_id: UUID) -> ImportPartDetail:
    part = await get_part(session, part_id)
    found = await things_of(session, part_id)
    path_of = await paths_of(session, found)
    pieces = path_of or await pieces_of(session, part_id)
    things = [(each, None if each.becomes is None else BECOMES.validate_python(each.becomes)) for each in found]
    same = {each.same_as for _, each in things if isinstance(each, TaskBecomes) and each.same_as}
    there = {each.id: _there(each) for each in (await session.execute(select(Item).where(Item.id.in_(same)))).scalars()}
    page_of = await _pages_there(session, things)
    questions = [
        ImportQuestionView(
            id=each.id,
            title=each.title,
            options=[KeptOption.model_validate(option).label for option in each.options],
            answer=each.answer,
        )
        for each in await questions_of(session, part_id)
    ]
    makings = await makings_of(session, [each.id for each in found]) if part.answer == "kept" else {}
    shown = [
        ImportThingView(
            id=each.id,
            paths=list(dict.fromkeys(path_of[piece_id] for piece_id in each.piece_ids if piece_id in path_of)),
            becomes=becomes,
            there=there.get(becomes.same_as) if isinstance(becomes, TaskBecomes) and becomes.same_as else None,
            page=page_of.get(each.id),
            why=each.why,
            outcome=Outcome(each.outcome),
            making=STATE.validate_python(makings[each.id].state) if each.id in makings else None,
            missing=makings[each.id].missing if each.id in makings else None,
        )
        for each, becomes in things
    ]
    columns = [] if part.columns is None else _columns(Columns.model_validate(part.columns))
    return ImportPartDetail(**dict(_part(part, len(pieces))), columns=columns, things=shown, questions=questions)


def _columns(said: Columns) -> list[ColumnRead]:
    read = {
        "title": said.title,
        "due": said.due,
        "repeats": said.repeats,
        "priority": said.priority,
        "labels": said.labels,
        "project": said.project,
        "steps": said.steps,
        "step_of": said.step_of,
        "status": said.status,
        "done_on": said.done_when_filled,
    }
    named = [(name, column) for name, column in read.items() if column]
    named += [("notes", each) for each in said.notes]
    return [ColumnRead.model_validate({"column": column, "read_as": name}) for name, column in named]


async def _pages_there(
    session: AsyncSession, things: Sequence[tuple[ImportThing, AnyBecomes | None]]
) -> dict[UUID, str]:
    """By thing, the page that is there for a note."""
    notes = {thing.id: each for thing, each in things if isinstance(each, NoteBecomes)}
    if not notes:
        return {}
    there = list((await session.execute(select(BrainPage.path))).scalars())
    paths = {thing_id: await page_for(session, each, there) for thing_id, each in notes.items()}
    return {thing_id: path for thing_id, path in paths.items() if path in there}


def _there(item: Item) -> ImportedTaskNow:
    return ImportedTaskNow(
        id=item.id, title=item.title, notes=item.body, due=item.due, priority=item.priority, status=item.status
    )
