"""
What your yes to jobs, scripts and skills makes at once (features §4b): routines, off, and reminders.

The scripts and the skills are written after it (`making`), so a routine names some that aren't there yet: it can't be
tried before they are, and so it can't be turned on.
"""

from collections.abc import Collection, Mapping, Sequence
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.importing.becoming import BECOMES, AnyBecomes, Outcome
from jess.commands.importing.keeping import first_space
from jess.commands.importing.work import (
    ImportedPart,
    ReminderBecomes,
    RoutineBecomes,
    ScriptBecomes,
    SkillBecomes,
    StartsOnEvent,
)
from jess.commands.imports.deciding import Became
from jess.commands.items.common import OriginKind
from jess.commands.items.create import CreateItem
from jess.commands.reminders.commands import AddReminder
from jess.commands.reminders.views import At
from jess.commands.routines.in_use import in_use
from jess.commands.routines.rows import get_routine, write_routine
from jess.commands.routines.schedule import WhenHappens
from jess.commands.routines.spec import OwnPart, RoutinePartSpec, RoutineSpec, RoutineView, ScriptPart, SkillPart
from jess.db.import_part_models import ImportMaking, ImportThing
from jess.db.routine_models import MadeRoutine
from jess.db.time_models import Routine

type _Named = tuple[str, str]


async def keep_work(session: AsyncSession, things: Sequence[ImportThing]) -> dict[UUID, list[Became]]:
    """Of each routine and reminder, what its pieces became. `things`: all of the part, those you skipped too."""
    kept = {each.id: BECOMES.validate_python(each.becomes) for each in things if each.outcome == Outcome.PROPOSED}
    there = await library_names(session)
    made = await _made(session, kept, there)
    names = _names({key: each for key, each in kept.items() if key not in made}, there)
    names |= {(each.kind, each.name): (each.kind, each.name) for each in made.values()}
    coming = {name for _, name in names.values()}
    found: dict[UUID, list[Became]] = {}
    for thing in things:
        becomes = kept.get(thing.id)
        if thing.id in made:
            continue
        if isinstance(becomes, ScriptBecomes | SkillBecomes):
            # A try of before, as when you took your yes back, is no try of this one
            await session.execute(delete(ImportMaking).where(ImportMaking.thing_id == thing.id))
            await _note(session, thing, becomes.model_copy(update={"name": names[becomes.kind, becomes.name][1]}))
        elif isinstance(becomes, ReminderBecomes):
            item_id = await _remind(session, becomes, thing.piece_ids[0])
            found[thing.id] = [Became(kind="item", id=item_id) for _ in thing.piece_ids]
        elif isinstance(becomes, RoutineBecomes):
            if not (parts := _parts(becomes, names, there)):
                # You skipped all it would have run
                await _note(session, thing, becomes, Outcome.SKIPPED)
                continue
            becomes = becomes.model_copy(update={"parts": tuple(parts)})
            routine_id = await _routine(session, becomes, coming)
            await _note(session, thing, becomes.model_copy(update={"same_as": routine_id}))
            found[thing.id] = [Became(kind="routine", id=routine_id) for _ in thing.piece_ids]
    return found


async def _made(
    session: AsyncSession, kept: Mapping[UUID, AnyBecomes], there: Collection[_Named]
) -> dict[UUID, ScriptBecomes | SkillBecomes]:
    """Those in use since a yes of before that you took back: they aren't written twice."""
    query = select(ImportMaking.thing_id).where(ImportMaking.thing_id.in_(kept), ImportMaking.state == "made")
    found = {each: kept[each] for each in (await session.execute(query)).scalars()}
    return {
        thing_id: each
        for thing_id, each in found.items()
        if isinstance(each, ScriptBecomes | SkillBecomes) and (each.kind, each.name) in there
    }


async def library_names(session: AsyncSession) -> set[_Named]:
    there = await in_use(session)
    scripts = {each.rpartition("/")[2].removesuffix(".py") for each in there if each.endswith(".py")}
    return {("script", each) for each in scripts} | {("skill", each) for each in there if "/" not in each}


def _names(kept: Mapping[UUID, AnyBecomes], there: Collection[_Named]) -> dict[_Named, _Named]:
    """What each is called from now on: another name when one was taken since the card."""
    found: dict[_Named, _Named] = {}
    for each in kept.values():
        if not isinstance(each, ScriptBecomes | SkillBecomes):
            continue
        name, number = each.name, 2
        while not each.update and ((each.kind, name) in there or (each.kind, name) in found.values()):
            dash = "_" if isinstance(each, ScriptBecomes) else "-"
            name, number = f"{each.name[:55]}{dash}{number}", number + 1
        found[each.kind, each.name] = (each.kind, name)
    return found


def _parts(routine: RoutineBecomes, names: Mapping[_Named, _Named], there: Collection[_Named]) -> list[ImportedPart]:
    """Without those you skipped, unless Jess has them already."""
    found = list[ImportedPart]()
    for each in routine.parts:
        if isinstance(each, OwnPart):
            found.append(each)
            continue
        named = ("script", each.script) if isinstance(each, ScriptPart) else ("skill", each.skill)
        if named not in names and named not in there:
            continue
        name = names.get(named, named)[1]
        change = {"script": name} if isinstance(each, ScriptPart) else {"skill": name}
        found.append(each.model_copy(update=change))
    return found


async def _routine(session: AsyncSession, becomes: RoutineBecomes, coming: Collection[str]) -> UUID:
    schedule = becomes.schedule
    schedule = WhenHappens(event=schedule.event) if isinstance(schedule, StartsOnEvent) else schedule
    if becomes.same_as is None:
        parts = tuple(RoutinePartSpec(part=each) for each in becomes.parts)
        spec = RoutineSpec(name=becomes.name, schedule=schedule, parts=parts)
        return await write_routine(session, spec, None, asked=True, coming=coming)
    was = await get_routine(session, becomes.same_as, lock=True)
    parts = tuple(_as_it_was(each, was) for each in becomes.parts)
    spec = RoutineSpec(name=was.name, schedule=schedule, answered=was.answered, parts=parts)
    await write_routine(session, spec, was, coming=coming)
    if any(each.part_gone for each in (await get_routine(session, was.id)).parts):
        # It has something you never saw run: it is off until you try it, as a new one
        await session.execute(update(MadeRoutine).where(MadeRoutine.id == was.id).values(asked=True))
        await session.execute(delete(Routine).where(Routine.name == was.runs_as))
    return was.id


def _as_it_was(part: ImportedPart, was: RoutineView) -> RoutinePartSpec:
    """The part it has already, with its place in what it showed."""
    same = next((each for each in was.parts if _same(each.part, part)), None)
    return RoutinePartSpec(part=part) if same is None else RoutinePartSpec(id=same.id, is_on=same.is_on, part=part)


def _same(one: object, other: ImportedPart) -> bool:
    if isinstance(one, ScriptPart) and isinstance(other, ScriptPart):
        return one.script == other.script
    if isinstance(one, SkillPart) and isinstance(other, SkillPart):
        return one.skill == other.skill
    return one == other


async def _remind(session: AsyncSession, becomes: ReminderBecomes, piece_id: UUID) -> UUID:
    new = CreateItem(
        title=becomes.title,
        body=becomes.notes,
        space_id=await first_space(session),
        origin_kind=OriginKind.IMPORT,
        origin_ref=piece_id,
        tainted=True,
    )
    item_id = (await new.apply(session)).value.id
    if becomes.at > await database_now(session):
        # Past it, the task is there: a part may have waited for your yes for weeks
        await AddReminder(item_id=item_id, when=At(at=becomes.at)).apply(session)
    return item_id


async def _note(
    session: AsyncSession, thing: ImportThing, becomes: AnyBecomes, outcome: Outcome = Outcome.PROPOSED
) -> None:
    thing.becomes, thing.outcome = becomes.model_dump(mode="json"), outcome
    values = {"becomes": thing.becomes, "outcome": outcome}
    await session.execute(update(ImportThing).where(ImportThing.id == thing.id).values(**values))
