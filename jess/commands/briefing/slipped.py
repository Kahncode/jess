"""What slipped on a day and where it went (features §12, D153), as rows for the wrap and the next morning's brief."""

from datetime import date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.injection.origins import outside_items
from jess.commands.planning.slipped_day import SlippedTask, read_slipped
from jess.commands.routines.kinds import PartRow, RowLink


async def slipped_rows(session: AsyncSession, day: date, now: datetime) -> list[PartRow]:
    found = await read_slipped(session, day, now)
    tasks = [each for each in found.tasks if not each.done]
    outside = await outside_items(session, [each.item_id for each in tasks])
    rows = [_row(each, untrusted=each.item_id in outside) for each in tasks]
    if found.refusal is not None and any(each.now is None and each.decision_id is None for each in tasks):
        rows.append(PartRow(text="I can't read a calendar, so I gave nothing a new time yet", untrusted=False))
    return rows


def _row(task: SlippedTask, *, untrusted: bool) -> PartRow:
    note = "No new time yet" if task.now is None else "Moved to" if task.change_set_id else "Next planned"
    return PartRow(
        text=task.title,
        untrusted=untrusted,
        note=note,
        at=task.now.starts_at if task.now else None,
        ends_at=task.now.ends_at if task.now else None,
        link=RowLink(to="item", id=str(task.item_id)),
        undo=task.change_set_id,
    )
