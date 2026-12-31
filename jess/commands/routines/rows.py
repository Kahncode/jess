"""Reading routines from their rows, and writing them."""

import uuid
from collections.abc import Collection, Mapping
from typing import Any
from uuid import UUID

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import delete, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.marks import places
from jess.commands.brain.page import Page
from jess.commands.brain.pages import read_content
from jess.commands.brain.paths import CORE_FACTS, BadPathError
from jess.commands.brain.read import PageNotFoundError
from jess.commands.layer import CommandError, NotFoundError
from jess.commands.routines.kinds import PART_KINDS, part_kind
from jess.commands.routines.schedule import (
    AtTime,
    ConditionMet,
    Follows,
    FollowsHours,
    MeetingEnded,
    NewMail,
    Schedule,
    StartsOn,
    WhenHappens,
)
from jess.commands.routines.spec import (
    BuiltInPart,
    KeptOn,
    OwnPart,
    PartSpec,
    RoutinePartSpec,
    RoutinePartView,
    RoutineSpec,
    RoutineView,
    ScriptPart,
    Shipped,
    SkillPart,
)
from jess.commands.skills.recorded import now_named
from jess.commands.skills.uses import merged_skills
from jess.db.brain_models import BrainPage
from jess.db.library_models import LibraryFile
from jess.db.routine_models import MadeRoutine, RoutinePart
from jess.db.skill_models import SkillRow
from jess.db.time_models import Routine
from jess.db.user import require_user
from jess.library.tree import script_path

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


class NotInUseError(CommandError):
    """A script or a skill that isn't there, or isn't in use."""

    status = 422
    code = "not_in_use"

    def __init__(self, name: str) -> None:
        super().__init__(f"There is no script or skill in use named {name}")


class NoPlaceError(CommandError):
    """A template without a place for Jess: a copy of it could never be written in."""

    status = 422
    code = "no_place_marked"

    def __init__(self) -> None:
        super().__init__("This template has no part marked for me, so I couldn't write anything in its copies")


def routine_of(routine_id: UUID) -> str:
    return f"{PREFIX}{routine_id.hex}"


_STARTS_ON: TypeAdapter[StartsOn] = TypeAdapter(StartsOn)


def schedule_of(row: MadeRoutine) -> Schedule:
    if row.event is not None:
        given = {"who": row.event_who, "project_id": row.event_project_id, "condition": row.event_condition}
        event = _STARTS_ON.validate_python({"on": row.event} | {key: each for key, each in given.items() if each})
        return WhenHappens(event=event)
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
    there, merged = await in_use(session), await merged_skills(session)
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
            asked=row.asked,
            parts=tuple(_part(each, paths, there, merged) for each in parts if each.routine_id == row.id),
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


async def in_use(session: AsyncSession) -> set[str]:
    """The scripts, by their paths, and the skills, by their names."""
    scripts = (await session.execute(select(LibraryFile.path).where(LibraryFile.in_use.is_not(None)))).scalars()
    skills = (await session.execute(select(SkillRow.name).where(SkillRow.text.is_not(None)))).scalars()
    return {*scripts, *skills}


def _library_part(row: RoutinePart, there: set[str], merged: Mapping[str, str]) -> RoutinePartView | None:
    """One that follows a skill which became part of another follows the one left."""
    settings = row.settings or {}
    if row.script is not None:
        part: PartSpec = ScriptPart(script=row.script, settings=settings)
        name, gone = row.script.replace("_", " "), script_path(row.script) not in there
    elif row.skill is not None:
        skill = now_named(row.skill, merged)
        part = SkillPart(skill=skill, settings=settings)
        name, gone = skill.replace("-", " "), skill not in there
    else:
        return None
    said = name[:1].upper() + name[1:]
    return RoutinePartView(id=row.id, is_on=row.is_on, name=said, part=part, page_gone=False, part_gone=gone)


def _part(row: RoutinePart, paths: dict[UUID, str], there: set[str], merged: Mapping[str, str]) -> RoutinePartView:
    if (found := _library_part(row, there, merged)) is not None:
        return found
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


async def write_routine(  # noqa: PLR0913 - the routine, and what it is to be
    session: AsyncSession,
    spec: RoutineSpec,
    was: RoutineView | None,
    shipped: Shipped | None = None,
    *,
    asked: bool = False,
    coming: Collection[str] = (),
) -> UUID:
    """
    The routine's rows as the spec says. A part that stays keeps its row; one left out goes.

    `coming`: the scripts and skills that are still to be written. It can't be tried before they are in use.
    """
    user_id = await require_user(session)
    routine_id = was.id if was else uuid.uuid7()
    values = {"name": spec.name, "answered": spec.answered, **_time_values(spec.schedule)}
    if was is None:
        await session.execute(
            insert(MadeRoutine).values(id=routine_id, user_id=user_id, shipped=shipped, asked=asked, **values)
        )
    else:
        await session.execute(update(MadeRoutine).where(MadeRoutine.id == routine_id).values(**values))
    values_of_parts = await part_values(session, spec, was, coming)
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
    columns = ("follows", "at", "days", "event", "event_who", "event_project_id", "event_condition")
    none: dict[str, Any] = dict.fromkeys(columns) | {"monthly": False}
    if isinstance(schedule, FollowsHours):
        return none | {"follows": schedule.follows.value}
    if isinstance(schedule, AtTime):
        return none | {"at": schedule.at, "days": list(schedule.days), "monthly": schedule.monthly}
    event = schedule.event
    values = none | {"event": event.on}
    if isinstance(event, NewMail | MeetingEnded):
        values |= {"event_who": event.who, "event_project_id": event.project_id}
    elif isinstance(event, ConditionMet):
        values["event_condition"] = event.condition.model_dump(mode="json")
    return values


async def part_values(
    session: AsyncSession, spec: RoutineSpec, was: RoutineView | None, coming: Collection[str] = ()
) -> list[dict[str, Any]]:
    """The columns of each part, in order. Refused when one couldn't run, or isn't of this routine."""
    before = {each.id: each for each in was.parts} if was else {}
    if not {each.id for each in spec.parts if each.id is not None} <= before.keys():
        raise PartNotFoundError
    return [await _part_values(session, each, before.get(each.id) if each.id else None, coming) for each in spec.parts]


async def _part_values(
    session: AsyncSession, spec: RoutinePartSpec, was: RoutinePartView | None, coming: Collection[str]
) -> dict[str, Any]:
    columns = ("kind", "settings", "name", "words", "script", "skill", "page_id", "new_page")
    values: dict[str, Any] = {"is_on": spec.is_on, **dict.fromkeys(columns)}
    if isinstance(spec.part, BuiltInPart):
        return values | {"kind": spec.part.kind, "settings": _settings(spec.part)}
    if isinstance(spec.part, ScriptPart | SkillPart):
        if was is None or was.part != spec.part:
            await _refuse_unknown(session, spec.part, coming)
        named = {"script": spec.part.script} if isinstance(spec.part, ScriptPart) else {"skill": spec.part.skill}
        return values | named | {"settings": spec.part.settings}
    values |= {"name": spec.part.name, "words": spec.part.words}
    if was is not None and was.page_gone and isinstance(was.part, OwnPart) and was.part.kept_on == spec.part.kept_on:
        return values  # as it was: the page may come back
    kept = spec.part.kept_on
    page_id = None if kept is None else await page_id_of(session, kept)
    return values | {"page_id": page_id, "new_page": kept.new if kept else None}


async def _refuse_unknown(session: AsyncSession, part: ScriptPart | SkillPart, coming: Collection[str]) -> None:
    name, path = (part.script, script_path(part.script)) if isinstance(part, ScriptPart) else (part.skill, part.skill)
    if name not in coming and path not in await in_use(session):
        raise NotInUseError(name)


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
