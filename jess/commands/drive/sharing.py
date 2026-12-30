"""
Confidentiality of Drive (features §18, tech §1.5): a text for someone else, by a run that read a file there.

Nothing says whose matter a file in Drive is, so the card always says that one was used. Its name isn't kept.
"""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.deciding import Wanted, register_check
from jess.commands.effects.saying import bold, listed
from jess.db.run_models import RunSource


@register_check
async def files_in_drive(session: AsyncSession, wanted: Wanted) -> str | None:
    declared, run_id = wanted.declared, wanted.asker.run_id
    if declared.text is None or not declared.reaches_others or run_id is None:
        return None
    read = RunSource.file_id.is_not(None)
    # What it changes, those who see it have already
    if declared.file is not None and declared.file.file is not None:
        read &= RunSource.file_id != declared.file.file
    query = select(func.count(RunSource.file_id.distinct())).where(RunSource.run_id == run_id, read)
    if not (count := (await session.execute(query)).scalar_one()):
        return None
    what = "a file in your Drive" if count == 1 else f"{count} files in your Drive"
    whom = [bold(each.address) for each in declared.recipients]
    return f"The text uses {what}, and this goes to {listed(whom) if whom else "people I can't name"}."
