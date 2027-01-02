"""What a routine that goes on leaves out while a space is off (tech §3.11): whatever it shows of that space."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.routines.kinds import PartRow
from jess.commands.time_off.about import about_cards, spaces_of
from jess.commands.time_off.away import off_now, read_away
from jess.db.models import Space


async def without_off(session: AsyncSession, rows: Sequence[PartRow], now: datetime) -> list[PartRow]:
    """By what each row opens. A part that picks a few leaves them out itself first, so that others take their place."""
    if not rows or not (off := await off_now(session, now)):
        return list(rows)
    cards = {UUID(row.link.id) for row in rows if row.link and row.link.to == "decision"}
    things = {UUID(row.link.id) for row in rows if row.link and row.link.to in {"item", "event", "email"}}
    about = {each: frozenset({space_id}) for each, space_id in (await spaces_of(session, things)).items()}
    about |= await about_cards(session, cards)

    def is_off(row: PartRow) -> bool:
        if row.link is None or row.link.to in {"chat", "page"}:
            return False
        of = about.get(UUID(row.link.id))
        return bool(of) and of <= off

    return [row for row in rows if not is_off(row)]


async def left_out(session: AsyncSession, now: datetime) -> frozenset[UUID]:
    """The spaces left out of what you answer. None once everything is off: it is there as you, or a rule, asked for it."""
    away = await read_away(session, now)
    off = away.off_at(now)
    return frozenset() if off == away.off.spaces else off


async def off_words(session: AsyncSession, now: datetime) -> str:
    """For a part of your own, which a model works on."""
    if not (off := await left_out(session, now)):
        return ""
    names = (await session.execute(select(Space.name).where(Space.id.in_(off)).order_by(Space.name))).scalars()
    return f" The user is off {' and '.join(names)} now: leave out everything about it."
