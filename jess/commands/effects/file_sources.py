"""
Confidentiality of the files you added (features §18, tech §1.5): those a run had read, beside whom its text goes to.

Until a file is split by topic, nothing says whom or what it is about, so it goes to nobody else without a warning,
unless your own message names it.
"""

from pathlib import PurePath

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.deciding import Wanted, register_check
from jess.commands.effects.saying import bold, listed
from jess.commands.effects.your_words import names, your_words
from jess.db.run_models import RunSource
from jess.db.source_models import SourceRow


@register_check
async def files(session: AsyncSession, wanted: Wanted) -> str | None:
    declared, run_id = wanted.declared, wanted.asker.run_id
    if declared.text is None or not declared.reaches_others or run_id is None:
        return None
    read = select(RunSource.source_id, SourceRow.name).outerjoin(SourceRow, SourceRow.id == RunSource.source_id)
    read = read.where(RunSource.run_id == run_id, RunSource.source_id.is_not(None)).order_by(RunSource.id)
    yours = "\n".join(await your_words(session, run_id))
    found = [
        "a file you deleted since" if name is None else f"the file {bold(name)}"
        for _, name in (await session.execute(read)).all()
        if name is None or not (names(yours, name) or names(yours, PurePath(name).stem))
    ]
    if not found:
        return None
    whom = [bold(each.address) for each in declared.recipients]
    return f"The text uses {listed(dict.fromkeys(found))}, and this goes to {listed(whom) if whom else "people I can't name"}."
