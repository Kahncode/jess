"""Reading routines from their rows, and writing them."""

import uuid
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import delete, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.marks import places
from jess.commands.brain.page import Page
from jess.commands.brain.pages import read_content
from jess.commands.brain.paths import CORE_FACTS, BadPathError
from jess.commands.brain.read import PageNotFoundError
from jess.commands.layer import CommandError, NotFoundError
from jess.commands.routines.kinds import PART_KINDS, part_kind
from jess.commands.routines.schedule import AtTime, Follows, FollowsHours, Schedule
from jess.commands.routines.spec import (
    BuiltInPart,
    KeptOn,
    OwnPart,
    PartSpec,
    RoutinePartSpec,
    RoutinePartView,
    RoutineSpec,
    RoutineView,
    Shipped,
)
from jess.db.brain_models import BrainPage
from jess.db.routine_models import MadeRoutine, RoutinePart
from jess.db.time_models import Routine
from jess.db.user import require_user

PREFIX = "routines.r"
# A page that is gone still has to be shown as something
_GONE = "gone.md"


class MadeRoutineNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such routine")


class PartNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("This routine has no such part")


class PartSettingsError(CommandError):
    status = 422
    code = "part_settings"

    def __init__(self, name: str) -> None:
        super().__init__(f'These settings aren\'t valid for the part "{name}"')


class NoPlaceError(CommandError):
    """A template without a place for Jess: a copy of it could never be written in."""

    status = 422
    code = "no_place_marked"

    def __init__(self) -> None:
        super().__init__("This template has no part marked for me, so I couldn't write anything in its copies")


def routine_of(routine_id: UUID) -> str:
    return f"{PREFIX}{routine_id.hex}"


def schedule_of(row: MadeRoutine) -> Schedule:
    if row.follows is not None:
        return FollowsHours(follows=Follows(row.follows))
    assert row.at is not None  # noqa: S101 - `ck_made_routines_time`
    return AtTime(at=row.at, days=tuple(row.days or ()), monthly=row.monthly)


async def list_routines(session: AsyncSession) -> list[RoutineView]:
    """The oldest first."""
    fresh = {"populate_existing": True}
    rows = (
        (await session.execute(select(MadeRoutine).order_by(MadeRoutine.id).execution_options(**fresh))).scalars().all()
    )
    query = select(RoutinePart).order_by(RoutinePart.position, RoutinePart.id).execution_options(**fresh)
    parts = (await session.execute(query)).scalars().all()
    paths: dict[UUID, str] = {
        each.id: each.path for each in await session.execute(select(BrainPage.id, BrainPage.path))
    }
    on = set((await session.execute(select(Routine.name))).scalars())
    return [
        RoutineView(
            id=row.id,
            runs_as=routine_of(row.id),
            is_on=routine_of(row.id) in on,
            name=row.name,
            shipped=Shipped(row.shipped) if row.shipped else None,
            schedule=schedule_of(row),
            answered=row.answered,
            parts=tuple(_part(each, paths) for each in parts if each.routine_id == row.id),
        )
        for row in rows
    ]


async def get_routine(session: AsyncSession, routine_id: UUID, *, lock: bool = False) -> RoutineView:
    if lock:
        await session.execute(select(MadeRoutine.id).where(MadeRoutine.id == routine_id).with_for_update())
    found = next((each for each in await list_routines(session) if each.id == routine_id), None)
    if found is None:
        raise MadeRoutineNotFoundError
    return found


def _part(row: RoutinePart, paths: dict[UUID, str]) -> RoutinePartView:
    if row.kind is not None:
        kind = PART_KINDS.get(row.kind)
        part: PartSpec = BuiltInPart(kind=row.kind, settings=row.settings or {})
        return RoutinePartView(
            id=row.id, is_on=row.is_on, name=kind.label if kind else row.kind, part=part, page_gone=False
        )
    kept = None
    if row.page_id is not None:
        kept = KeptOn.model_validate({"page": paths.get(row.page_id, _GONE), "new": row.new_page})
    part = OwnPart(name=row.name or "", words=row.words or "", kept_on=kept)
    gone = row.page_id is not None and row.page_id not in paths
    return RoutinePartView(id=row.id, is_on=row.is_on, name=part.name, part=part, page_gone=gone)


async def write_routine(
    session: AsyncSession, spec: RoutineSpec, was: RoutineView | None, shipped: Shipped | None = None
) -> UUID:
    """The routine's rows as the spec says. A part that stays keeps its row; one left out goes."""
    user_id = await require_user(session)
    routine_id = was.id if was else uuid.uuid7()
    values = {"name": spec.name, "answered": spec.answered, **_time_values(spec.schedule)}
    if was is None:
        await session.execute(insert(MadeRoutine).values(id=routine_id, user_id=user_id, shipped=shipped, **values))
    else:
        await session.execute(update(MadeRoutine).where(MadeRoutine.id == routine_id).values(**values))
    values_of_parts = await part_values(session, spec, was)
    kept = {each.id for each in spec.parts if each.id is not None}
    if was is not None and (gone := {each.id for each in was.parts} - kept):
        await session.execute(delete(RoutinePart).where(RoutinePart.id.in_(gone)))
    for position, (each, columns) in enumerate(zip(spec.parts, values_of_parts, strict=True)):
        if each.id is None:
            ids = {"id": uuid.uuid7(), "user_id": user_id, "routine_id": routine_id}
            await session.execute(insert(RoutinePart).values(**ids, position=position, **columns))
        else:
            changed = update(RoutinePart).where(RoutinePart.id == each.id).values(position=position, **columns)
            await session.execute(changed)
    return routine_id


def _time_values(schedule: Schedule) -> dict[str, Any]:
    if isinstance(schedule, FollowsHours):
        return {"follows": schedule.follows.value, "at": None, "days": None, "monthly": False}
    return {"follows": None, "at": schedule.at, "days": list(schedule.days), "monthly": schedule.monthly}


async def part_values(session: AsyncSession, spec: RoutineSpec, was: RoutineView | None) -> list[dict[str, Any]]:
    """The columns of each part, in order. Refused when one couldn't run, or isn't of this routine."""
    before = {each.id: each for each in was.parts} if was else {}
    if not {each.id for each in spec.parts if each.id is not None} <= before.keys():
        raise PartNotFoundError
    return [await _part_values(session, each, before.get(each.id) if each.id else None) for each in spec.parts]


async def _part_values(session: AsyncSession, spec: RoutinePartSpec, was: RoutinePartView | None) -> dict[str, Any]:
    if isinstance(spec.part, BuiltInPart):
        settings = _settings(spec.part)
        own = dict.fromkeys(("name", "words", "page_id", "new_page"))
        return {"is_on": spec.is_on, "kind": spec.part.kind, "settings": settings, **own}
    values = {"is_on": spec.is_on, "kind": None, "settings": None, "name": spec.part.name, "words": spec.part.words}
    if was is not None and was.page_gone and isinstance(was.part, OwnPart) and was.part.kept_on == spec.part.kept_on:
        return values  # as it was: the page may come back
    kept = spec.part.kept_on
    page_id = None if kept is None else await page_id_of(session, kept)
    return values | {"page_id": page_id, "new_page": kept.new if kept else None}


def _settings(part: BuiltInPart) -> dict[str, Any]:
    kind = part_kind(part.kind)
    try:
        return kind.settings.model_validate(part.settings).model_dump(mode="json")
    except ValidationError as error:
        raise PartSettingsError(kind.label) from error


async def page_id_of(session: AsyncSession, kept: KeptOn) -> UUID:
    """Refused when it isn't there, or can't be kept on."""
    if kept.page == CORE_FACTS:
        # Read in every conversation, whoever's words it holds
        raise BadPathError(kept.page)
    page_id = (await session.execute(select(BrainPage.id).where(BrainPage.path == kept.page))).scalar_one_or_none()
    if page_id is None:
        raise PageNotFoundError
    if kept.new is not None and not places(Page.read(await read_content(session, kept.page) or b"")):
        raise NoPlaceError
    return page_id
