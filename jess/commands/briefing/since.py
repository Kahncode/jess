"""What happened since yesterday (features §10): what slipped, what came in, and what Jess did."""

from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute, aliased

from jess.commands.briefing.slipped import slipped_rows
from jess.commands.calendars.days import starts
from jess.commands.items.common import OPEN_STATUSES, OriginKind
from jess.commands.layer import Actor
from jess.commands.routines.kinds import NoSettings, PartKind, PartRow, RowLink, register_part
from jess.commands.time_off.away import off_now
from jess.commands.zones import zone_or_utc
from jess.db.effect_models import EffectRow
from jess.db.item_models import Item
from jess.db.models import ChangeSet

_MOST = 5
# What Jess closes by itself, sure of it, and tells you of: Undo opens it again
_CLOSED_BY_JESS = ("mail.close_answered", "mail.end_wait")

# Which spaces are told of, as a condition on a column
type Of = Callable[[InstrumentedAttribute[UUID] | InstrumentedAttribute[UUID | None]], ColumnElement[bool]]


async def since_yesterday(session: AsyncSession, _: NoSettings, now: datetime) -> list[PartRow]:
    """What slipped, then what came in, then what Jess did."""
    zone = await zone_or_utc(session)
    yesterday = now.astimezone(zone).date() - timedelta(days=1)
    since = starts(yesterday, zone)
    slipped = await slipped_rows(session, yesterday, now)
    off = await off_now(session, now)

    def on(space: InstrumentedAttribute[UUID] | InstrumentedAttribute[UUID | None]) -> ColumnElement[bool]:
        return space.is_(None) | space.not_in(off)

    return [*slipped, *await came_in(session, since, on), *await jess_did(session, since, on)]


async def came_in(session: AsyncSession, since: datetime, of: Of) -> list[PartRow]:
    """What Jess found for you in what others wrote."""
    query = select(Item.id, Item.title).where(
        Item.origin_kind == OriginKind.EXTRACTED,
        Item.created_at >= since,
        Item.status.in_(OPEN_STATUSES),
        of(Item.space_id),
    )
    found = (await session.execute(query.order_by(Item.id.desc()).limit(_MOST))).all()
    return [
        PartRow(text=title, untrusted=True, note="New", link=RowLink(to="item", id=str(item_id)))
        for item_id, title in found
    ]


async def jess_did(session: AsyncSession, since: datetime, of: Of) -> list[PartRow]:
    """What it did outside, and what it closed for you, the latest first. Someone else's words may be in both."""
    row, undo = ChangeSet, aliased(ChangeSet)
    closed = select(row.id, row.summary, row.created_at).where(
        row.command.in_(_CLOSED_BY_JESS), row.actor == Actor.JESS, row.created_at >= since, of(row.space_id)
    )
    closed = closed.where(~exists().where(undo.undoes == row.id))
    outside = select(EffectRow.title, EffectRow.finished_at).where(
        EffectRow.state == "done", EffectRow.finished_at >= since, EffectRow.level != "silent", of(EffectRow.space_id)
    )
    done = [
        (at, PartRow(text=summary, untrusted=True, note="Done by me", undo=change_set_id))
        for change_set_id, summary, at in await session.execute(closed)
    ]
    done += [
        (at, PartRow(text=title, untrusted=True, note="Done by me", at=at))
        for title, at in await session.execute(outside)
        if at is not None
    ]
    return [each for _, each in sorted(done, key=lambda one: (one[0], one[1].text), reverse=True)[:_MOST]]


SINCE = register_part(
    PartKind(
        "brief.since",
        "Since yesterday",
        NoSettings,
        since_yesterday,
        about="What slipped and where it went, what came in, and what I did",
    )
)
