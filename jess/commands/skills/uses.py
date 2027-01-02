"""
What became of each skill (tech §4.6): the runs that read it, the routines that use it, and what follows from them.

- A routine uses a skill once a part of its names it or a run of its read it, for as long as there is such a routine.
- Parked: nothing read it for 90 days, no routine uses it, and you didn't pin it or bring it back since. It is worked out
  each time, so one that is read again is back at once.
- Failing: the last two runs that followed the version in use went wrong. The run failed, or you corrected what it gave.
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, not_, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.parking import goes_on
from jess.commands.runs.registry import RunResult, every_routine
from jess.commands.skills.recorded import content_of, now_named
from jess.db.routine_models import RoutinePart, RoutineRun, RoutineRunPart
from jess.db.skill_models import SkillRow, SkillUse
from jess.db.time_models import Run
from jess.db.user import require_user

PARKED_AFTER = timedelta(days=90)
IN_A_ROW = 2


class NotUsedError(CommandError):
    code = "skill_not_used"

    def __init__(self, name: str) -> None:
        super().__init__(f"Nothing you gave the user followed the skill {name}")


@dataclass(frozen=True)
class Standing:
    # How many runs read it, and the last time one did
    uses: int = 0
    last_used: datetime | None = None
    # The names of those that use it
    routines: tuple[str, ...] = ()


@dataclass(frozen=True)
class WentWrong:
    """A run that followed it, and what you said of what it gave. None: the run failed."""

    run_id: UUID
    corrected: str | None


async def routine_of(session: AsyncSession, held: HeldRun) -> str | None:
    """The routine a run works for: its own, or the one its chat is a part of."""
    if held.routine is not None or held.chat_id is None:
        return held.routine
    from jess.commands.routines.rows import routine_of as name_of_made  # noqa: PLC0415 - routines use the runs

    mine = select(RoutineRun.routine_id).join(RoutineRunPart, RoutineRunPart.run_id == RoutineRun.run_id)
    routine_id = (
        await session.execute(mine.where(RoutineRunPart.chat_id == held.chat_id).limit(1))
    ).scalar_one_or_none()
    return None if routine_id is None else name_of_made(routine_id)


async def note_use(session: AsyncSession, held: HeldRun, row: SkillRow) -> None:
    """The run read it as it is now."""
    values = {"digest": content_of(row).digest if row.text is not None else None, "seen": row.seen}
    await _note(session, held.id, row.name, values | {"routine": await routine_of(session, held)})


async def _note(session: AsyncSession, run_id: UUID, name: str, values: dict[str, Any]) -> None:
    new = insert(SkillUse).values(run_id=run_id, skill=name, user_id=await require_user(session), **values)
    await session.execute(new.on_conflict_do_update(index_elements=["run_id", "skill"], set_=values))


async def merged_skills(session: AsyncSession) -> dict[str, str]:
    """What each skill that became part of another became part of."""
    query = select(SkillRow.name, SkillRow.merged_into).where(SkillRow.merged_into.is_not(None))
    return {name: str(into) for name, into in (await session.execute(query)).all()}


async def standings(session: AsyncSession) -> dict[str, Standing]:
    """By the names they have now: one that became part of another gave it its uses and its routines."""
    counted = select(SkillUse.skill, func.count(), func.max(SkillUse.created_at)).group_by(SkillUse.skill)
    merged, used = await merged_skills(session), dict[str, tuple[int, datetime]]()
    for name, count, last in (await session.execute(counted)).all():
        before = used.get(now := now_named(name, merged), (0, last))
        used[now] = (before[0] + count, max(before[1], last))
    of_routines = select(SkillUse.skill, SkillUse.routine).where(SkillUse.routine.is_not(None)).distinct()
    pairs = (await session.execute(of_routines)).all()
    there = await every_routine(session) if pairs else {}
    routines: dict[str, set[str]] = {}
    for name, routine in pairs:
        if routine in there:
            routines.setdefault(now_named(name, merged), set()).add(routine)
    for name, routine in await _named_in_parts(session):
        routines.setdefault(now_named(name, merged), set()).add(routine)
    return {
        name: Standing(*used.get(name, (0, None)), tuple(sorted(routines.get(name, ()))))
        for name in used.keys() | routines.keys()
    }


async def _named_in_parts(session: AsyncSession) -> list[tuple[str, str]]:
    """The skills that a part of a routine follows, whether it ran or not, each with the routine."""
    from jess.commands.routines.rows import routine_of as name_of_made  # noqa: PLC0415 - routines use the runs

    query = select(RoutinePart.skill, RoutinePart.routine_id).where(RoutinePart.skill.is_not(None)).distinct()
    return [(skill, name_of_made(routine_id)) for skill, routine_id in (await session.execute(query)).all() if skill]


def is_parked(row: SkillRow, standing: Standing, now: datetime) -> bool:
    last = max(filter(None, (standing.last_used, row.changed_at, row.brought_back_at)))
    return not row.pinned and not standing.routines and last <= now - PARKED_AFTER


async def went_wrong(session: AsyncSession, name: str) -> int:
    """How many of the runs that read it, or one that became part of it, failed, or gave what you corrected."""
    merged = await merged_skills(session)
    names = {name, *(each for each in merged if now_named(each, merged) == name)}
    wrong = or_(SkillUse.corrected.is_not(None), Run.result == RunResult.FAILED)
    query = select(func.count()).select_from(SkillUse).join(Run, Run.id == SkillUse.run_id)
    return (await session.execute(query.where(SkillUse.skill.in_(names), wrong))).scalar_one()


async def failing(session: AsyncSession, row: SkillRow) -> list[WentWrong]:
    """The last two that went wrong, the latest first. Empty: it isn't failing."""
    ended = or_(
        SkillUse.corrected.is_not(None),
        # One that asked you, or whose models rest, goes on in another run, which carries its uses
        # And one that tried again after a correction only shows it is right once you had nothing to say of the next
        (Run.status == "finished") & not_(goes_on()) & (SkillUse.retry.is_(False) | (Run.result == RunResult.FAILED)),
    )
    query = (
        select(SkillUse.run_id, SkillUse.corrected, Run.result)
        .join(Run, Run.id == SkillUse.run_id)
        .where(SkillUse.skill == row.name, SkillUse.digest == content_of(row).digest, ended)
        .order_by(SkillUse.created_at.desc(), SkillUse.run_id.desc())
        .limit(IN_A_ROW)
    )
    last = (await session.execute(query)).all()
    wrong = [WentWrong(run_id, said) for run_id, said, result in last if said or result == RunResult.FAILED]
    return wrong if len(wrong) == IN_A_ROW else []


async def failing_of(session: AsyncSession, routine: str) -> list[str]:
    """The skills this routine uses that failed twice in a row, by name."""
    query, merged = select(SkillUse.skill).where(SkillUse.routine == routine).distinct(), await merged_skills(session)
    used = {now_named(name, merged) for name in (await session.execute(query)).scalars()}
    return sorted([row.name for row in (await rows_named(session, used)).values() if await failing(session, row)])


async def note_correction(session: AsyncSession, held: HeldRun, name: str, said: str) -> None:
    """
    You said that what the skill gave is wrong: kept with the last run that followed it, in this chat first.

    The run that tries again in this chat follows it too, so correcting it again is the second time.
    """
    query = (
        select(SkillUse)
        .join(Run, Run.id == SkillUse.run_id)
        .where(SkillUse.skill == name, SkillUse.run_id != held.id)
        .order_by(SkillUse.created_at.desc(), SkillUse.run_id.desc())
        .limit(1)
    )
    here = (await session.execute(query.where(Run.chat_id == held.chat_id))).scalar_one_or_none()
    last = here or (await session.execute(query.where(Run.status == "finished"))).scalar_one_or_none()
    if last is None:
        raise NotUsedError(name)
    mine = SkillUse.run_id == last.run_id, SkillUse.skill == name
    await session.execute(update(SkillUse).where(*mine).values(corrected=said))
    if here is not None:
        await _note(
            session, held.id, name, {"digest": last.digest, "seen": last.seen, "routine": last.routine, "retry": True}
        )


async def carry_uses(session: AsyncSession, of: UUID, to: UUID) -> None:
    """A run that goes on from another, as from your answer, still follows what that one had read."""
    columns = ("skill", "user_id", "digest", "seen", "routine", "retry")
    uses = select(SkillUse.__table__.c["skill"], *(SkillUse.__table__.c[name] for name in columns[1:]))
    for row in (await session.execute(uses.where(SkillUse.run_id == of))).mappings():
        await session.execute(insert(SkillUse).values(run_id=to, **row).on_conflict_do_nothing())


async def used_by_run(session: AsyncSession, run_id: UUID, chat_id: UUID | None) -> dict[str, SkillUse]:
    """The skills in what a run knows, as last read: its own, and those its chat read before it."""
    query = select(SkillUse).join(Run, Run.id == SkillUse.run_id).order_by(SkillUse.created_at)
    known = SkillUse.run_id == run_id if chat_id is None else or_(SkillUse.run_id == run_id, Run.chat_id == chat_id)
    return {each.skill: each for each in (await session.execute(query.where(known))).scalars()}


async def rows_named(session: AsyncSession, names: Collection[str]) -> dict[str, SkillRow]:
    query = select(SkillRow).where(SkillRow.name.in_(names), SkillRow.text.is_not(None))
    return {row.name: row for row in (await session.execute(query)).scalars()}
