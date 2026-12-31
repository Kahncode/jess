"""Who uses a script or a skill: the routines whose parts name it or whose runs ran it, the scripts written on it, and your planning rules."""

from collections.abc import Iterable
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.runs.registry import every_routine
from jess.commands.runs.routines import label
from jess.db.library_models import LibraryFile
from jess.db.routine_models import RoutinePart, RoutineRun, RoutineRunPart
from jess.db.scheduling_models import SchedulingRule
from jess.db.skill_models import SkillRow
from jess.db.time_models import Run
from jess.library.tree import is_script, script_name


class RoutineNamed(BaseModel):
    routine: str
    # In plain words, as Automations shows it
    name: str


class Used(BaseModel):
    kind: Literal["script", "skill"]
    name: str


async def routines_named(session: AsyncSession, routines: Iterable[str]) -> list[RoutineNamed]:
    """Those there still are, by name."""
    there = await every_routine(session)
    found = [
        RoutineNamed(routine=each, name=there[each].check_in or await label(session, each))
        for each in set(routines)
        if each in there
    ]
    return sorted(found, key=lambda each: each.name)


async def routines_of_scripts(session: AsyncSession) -> dict[str, set[str]]:
    """By script: the routines a part of which names it, a run of which ran it, or whose chat did."""
    from jess.commands.routines.rows import routine_of  # noqa: PLC0415 - routines use the runs, which use the library

    asked = aliased(Run)
    query = (
        select(Run.script, asked.routine, RoutineRun.routine_id)
        .join(asked, asked.id == Run.parent_run_id)
        .outerjoin(RoutineRunPart, RoutineRunPart.chat_id == asked.chat_id)
        .outerjoin(RoutineRun, RoutineRun.run_id == RoutineRunPart.run_id)
        .where(Run.script.is_not(None), or_(asked.routine.is_not(None), RoutineRun.routine_id.is_not(None)))
        .distinct()
    )
    found: dict[str, set[str]] = {}
    for script, routine, routine_id in (await session.execute(query)).all():
        found.setdefault(str(script), set()).add(routine or routine_of(UUID(str(routine_id))))
    named = select(RoutinePart.script, RoutinePart.routine_id).where(RoutinePart.script.is_not(None)).distinct()
    for script, routine_id in (await session.execute(named)).all():
        found.setdefault(str(script), set()).add(routine_of(routine_id))
    return found


async def used_by_routines(session: AsyncSession) -> dict[str, list[Used]]:
    """By routine: the scripts and the skills in use that its parts name or its runs used."""
    from jess.commands.skills.uses import standings  # noqa: PLC0415 - skills use the library

    there = {
        script_name(path)
        for path in (await session.execute(select(LibraryFile.path).where(LibraryFile.in_use.is_not(None)))).scalars()
        if is_script(path)
    }
    skills = set((await session.execute(select(SkillRow.name).where(SkillRow.text.is_not(None)))).scalars())
    found: dict[str, list[Used]] = {}
    for script, routines in sorted((await routines_of_scripts(session)).items()):
        for routine in routines if script in there else ():
            found.setdefault(routine, []).append(Used(kind="script", name=script))
    for skill, standing in sorted((await standings(session)).items()):
        for routine in standing.routines if skill in skills else ():
            found.setdefault(routine, []).append(Used(kind="skill", name=skill))
    return found


async def rules_of(session: AsyncSession, script: str) -> list[str]:
    """Your planning rules it says, in your words."""
    query = select(SchedulingRule.words).where(SchedulingRule.script == script).order_by(SchedulingRule.id)
    return [str(each) for each in (await session.execute(query)).scalars()]


async def skills_calling(session: AsyncSession, script: str) -> list[str]:
    query = select(SkillRow.name).where(SkillRow.text.is_not(None), SkillRow.scripts.contains([script]))
    return sorted((await session.execute(query)).scalars())
