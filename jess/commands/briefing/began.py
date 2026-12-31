"""What the evening wrap says of the work Jess began by itself (features §9), as you allow its kind."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.briefing.evening import wrapped_span
from jess.commands.injection.origins import outside_items
from jess.commands.routines.kinds import NoSettings, PartKind, PartRow, RowLink, register_part
from jess.db.item_work_models import ItemWork
from jess.db.models import Change, Item
from jess.db.time_models import Run
from jess.db.work_offer_models import WorkOffer


async def began(session: AsyncSession, _: NoSettings, now: datetime) -> list[PartRow]:
    """In the order it began. What was undone, or corrected, isn't told again."""
    span = (await wrapped_span(session, now))[1]
    # The change set in which it began, which Undo takes back
    undo = select(Change.change_set_id).where(
        Change.table_name == WorkOffer.__tablename__,
        Change.row_id == WorkOffer.id,
        Change.after["state"].astext == "began",
    )
    undo = undo.order_by(Change.id).limit(1).correlate(WorkOffer).scalar_subquery()
    query = select(Item.id, Item.title, WorkOffer.does, Run.tainted, undo.label("undo"))
    query = query.join(WorkOffer, WorkOffer.item_id == Item.id).join(ItemWork, ItemWork.offer_id == WorkOffer.id)
    query = query.outerjoin(Run, Run.id == WorkOffer.run_id)
    query = query.where(WorkOffer.state == "began", WorkOffer.corrected_at.is_(None))
    query = query.where(ItemWork.created_at >= span.starts_at, ItemWork.created_at < span.ends_at)
    rows = (await session.execute(query.order_by(ItemWork.created_at, ItemWork.id))).all()
    outside = await outside_items(session, {row.id for row in rows})
    return [
        PartRow(
            text=row.title,
            untrusted=row.id in outside or bool(row.tainted),
            link=RowLink(to="item", id=str(row.id)),
            note=f"Started by me: {row.does}",
            undo=row.undo,
        )
        for row in rows
    ]


BEGAN = register_part(
    PartKind(
        "wrap.began",
        "What I started",
        NoSettings,
        began,
        about="Work I began by myself, as you let me",
    )
)
