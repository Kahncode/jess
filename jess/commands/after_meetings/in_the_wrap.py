"""What the evening wrap says of meetings whose notes never came (features §5b): once, and nothing else tells of it."""

from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.routines.kinds import Moment, NoSettings, PartKind, PartRow, no_rows, register_part
from jess.db.notes_search_models import NotesSearch

# Without a wrap for longer, it is no news
_NEWS = timedelta(days=7)


async def without_notes(session: AsyncSession, now: datetime) -> list[NotesSearch]:
    """Those no wrap told of yet."""
    query = select(NotesSearch).where(
        NotesSearch.state == "none", NotesSearch.told_at.is_(None), NotesSearch.ends_at > now - _NEWS
    )
    return list((await session.execute(query.order_by(NotesSearch.starts_at, NotesSearch.id))).scalars())


async def _tell(session: AsyncSession, _: NoSettings, moment: Moment) -> Sequence[PartRow]:
    found = await without_notes(session, moment.now)
    told = update(NotesSearch).where(NotesSearch.id.in_([each.id for each in found]))
    await session.execute(told.values(told_at=moment.now))
    return [PartRow(text=each.title, untrusted=True, note="No notes came", at=each.starts_at) for each in found]


PART = register_part(
    PartKind(
        "wrap.no_notes",
        "Meetings without notes",
        NoSettings,
        no_rows,
        of_run=_tell,
        about="The meetings whose notes I looked for, for a day, and that never came",
    )
)
