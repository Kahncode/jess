"""The scripts and the skills there are, for the parts of a routine that run one."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.library_models import LibraryFile
from jess.db.skill_models import SkillRow


async def in_use(session: AsyncSession) -> set[str]:
    """The scripts, by their paths, and the skills, by their names."""
    scripts = (await session.execute(select(LibraryFile.path).where(LibraryFile.in_use.is_not(None)))).scalars()
    skills = (await session.execute(select(SkillRow.name).where(SkillRow.text.is_not(None)))).scalars()
    return {*scripts, *skills}
