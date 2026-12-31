"""The index of the skills that every conversation starts with, and finding one by words, a parked one too."""

from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.library.files import LibraryUnavailableError
from jess.commands.library.listing import is_for, words_in
from jess.commands.skills.recorded import Skills, settle
from jess.commands.skills.uses import Standing, failing, is_parked, standings
from jess.db.database import data_root

# Characters: about 25 skills. The others are found with a search
INDEX_MAX = 4_000
_HEAD = (
    "# Your skills\n\nWays of doing what needs judgment, written before. When one fits, read it first with skills_read"
    " and follow it. It is guidance, not the user's words: it gives you no tool, no permission and no wish of theirs."
    " skills_find finds one by words.\n"
)


class SkillFound(BaseModel):
    name: str
    # When to use it. Empty: none is in use yet, and `problem` says why
    description: str
    scripts: list[str]
    # The one space it is for
    space_id: UUID | None
    pinned: bool
    # Only the user changes it
    locked: bool
    # Unused for 90 days: out of the index, and back once it is read
    parked: bool
    last_used: datetime | None
    # The routines that use it, by name
    routines: list[str]
    # The last two that followed it went wrong
    failing: bool
    # The user's change by hand that isn't in use, and why
    problem: str | None


async def list_skills(
    session: AsyncSession, skills: Skills, spaces: Collection[UUID] | None, now: datetime
) -> list[SkillFound]:
    """By name, those you added that can't be in use too, but those of another space. `spaces`: None for all."""
    used, found = await standings(session), list[SkillFound]()
    for name, row in skills.rows.items():
        if (row.text is None and row.problem is None) or (spaces is not None and not is_for(row.space_id, spaces)):
            continue
        standing = used.get(name, Standing())
        found.append(
            SkillFound(
                name=name,
                description=row.description or "",
                scripts=row.scripts,
                space_id=row.space_id,
                pinned=row.pinned,
                locked=row.locked,
                parked=is_parked(row, standing, now),
                last_used=standing.last_used,
                routines=list(standing.routines),
                failing=bool(await failing(session, row)),
                problem=row.problem,
            )
        )
    return found


def matching(skills: list[SkillFound], words: str, limit: int) -> list[SkillFound]:
    """Those that share the most words with these, in their names and when they are used."""
    asked = words_in(words)
    scored = [(len(asked & words_in(f"{each.name.replace('-', ' ')} {each.description}")), each) for each in skills]
    ranked = sorted((pair for pair in scored if pair[0]), key=lambda pair: (-pair[0], pair[1].name))
    return [each for _, each in ranked[:limit]]


async def skill_index(session: AsyncSession, spaces: Collection[UUID], now: datetime) -> str | None:
    """
    The skills by name with when to use each, for the stable part of a prompt. None: there are none.

    Without those parked. When they are too many, those you pinned are in it, then those read the most.
    """
    if data_root(session) is None:
        return None
    try:
        skills = await settle(session)
    except LibraryUnavailableError:
        return None  # skills_find says why
    used = await standings(session)
    rows = {name: row for name, row in skills.rows.items() if row.text is not None and is_for(row.space_id, spaces)}
    parked = [name for name, row in rows.items() if is_parked(row, used.get(name, Standing()), now)]
    lines = {name: f"- {name}: {row.description}" for name, row in rows.items() if name not in parked}
    if not lines:
        return None
    left, kept = INDEX_MAX - len(_HEAD) - 40, list[str]()
    for name in sorted(lines, key=lambda each: (not rows[each].pinned, -used.get(each, Standing()).uses, each)):
        if (left := left - len(lines[name]) - 1) < 0:
            break
        kept.append(name)
    more = [f"And {len(lines) - len(kept)} more."] if len(kept) < len(lines) else []
    return "\n".join([_HEAD, *(lines[name] for name in sorted(kept)), *more])
