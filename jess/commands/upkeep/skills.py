"""
What the upkeep has to look at in the skills, found by code (tech §4.6): each one that changed, with those near it.

Those that come with Jess are left as they are, as is one you pinned, locked, or changed by hand and isn't in use. One
that nothing used for 90 days is parked by itself, so nothing is spent on it (`jess.commands.skills.uses`).
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.library.listing import script_index
from jess.commands.skills.recorded import Skills, content_of
from jess.commands.skills.uses import Standing, is_parked, standings
from jess.commands.tidying.grouping import Group, grouped
from jess.commands.upkeep.alike import share_most_words
from jess.db.skill_models import SkillRow
from jess.skills.written import body_of

# In one group, and so in one call of a model
MOST_SKILLS = 3
# How many of their words two have in common, to be asked about together
_WHEN, _HOW = 0.5, 0.6


@dataclass(frozen=True)
class Shelf:
    # Those that may be changed
    rows: Mapping[str, SkillRow]

    @property
    def digests(self) -> dict[str, str]:
        return {name: content_of(row).digest for name, row in self.rows.items()}

    def groups(self, changed: Collection[str]) -> list[Group]:
        return grouped(changed, self._near, MOST_SKILLS)

    def _near(self, name: str) -> list[str]:
        return [other for other, row in self.rows.items() if other != name and _alike(self.rows[name], row)]


def _alike(one: SkillRow, other: SkillRow) -> bool:
    if one.space_id != other.space_id:
        return False
    when, how = [[_when(each) for each in (one, other)], [body_of(each.text or "") for each in (one, other)]]
    return share_most_words(when[0], when[1], _WHEN) or share_most_words(how[0], how[1], _HOW)


def _when(row: SkillRow) -> str:
    return f"{row.name.replace('-', ' ')} {row.description}"


async def look(session: AsyncSession, skills: Skills, now: datetime) -> Shelf:
    used = await standings(session)
    rows = {
        name: row
        for name, row in skills.rows.items()
        if row.text is not None
        and row.problem is None
        and row.shipped_text is None
        and not (row.pinned or row.locked or is_parked(row, used.get(name, Standing()), now))
    }
    return Shelf(rows)


async def told(session: AsyncSession, rows: Sequence[SkillRow]) -> str:
    """What a model gets of a group: these skills whole, and which scripts there are."""
    said: list[str] = []
    for row in rows:
        said.append(f"The skill `{row.name}`:\n{row.text}")
        said.append(f"Its recorded example:\n{row.example}" if row.example else "It has no recorded example.")
    # Those of a group are for the same space
    index = await script_index(session, {each for row in rows if (each := row.space_id) is not None})
    return "\n\n".join([*said, *([index] if index else [])])
