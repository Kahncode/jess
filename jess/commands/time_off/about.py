"""
Which spaces a card, or what a routine shows, is about: time off holds what is about those that are off.

By the ids code kept with it, never by its words: its item, or the space it says, or else the accounts, events, emails
and items it names. One that names nothing is about no space.
"""

import json
import re
from collections.abc import Collection, Sequence
from uuid import UUID

from sqlalchemy import Select, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow, Connection
from jess.db.item_models import Item
from jess.db.mail_follow_models import MailFollow
from jess.db.mail_meeting_models import MailMeeting
from jess.db.mail_models import EmailRow, MailDraftRow
from jess.db.models import Decision, Space
from jess.db.reminder_models import Reminder
from jess.db.time_models import Routine

type About = frozenset[UUID]
NOTHING: About = frozenset()
_ID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")
_ROUTINE = re.compile(r"\broutines\.r([0-9a-f]{32})\b")


def _queries(ids: Collection[UUID]) -> list[Select[UUID, UUID]]:
    by_account = [
        select(row.id, Connection.space_id).join(Connection, Connection.id == row.connection_id).where(row.id.in_(ids))
        for row in (CalendarRow, EmailRow, MailDraftRow, MailFollow, MailMeeting)
    ]
    event, calendar = CalendarEventRow, CalendarRow
    events = select(event.id, Connection.space_id).join(calendar, calendar.id == event.calendar_id)
    return [
        select(Space.id, Space.id).where(Space.id.in_(ids)),
        select(Item.id, Item.space_id).where(Item.id.in_(ids)),
        select(Connection.id, Connection.space_id).where(Connection.id.in_(ids)),
        events.join(Connection, Connection.id == calendar.connection_id).where(event.id.in_(ids)),
        select(Reminder.id, Item.space_id).join(Item, Item.id == Reminder.item_id).where(Reminder.id.in_(ids)),
        *by_account,
    ]


async def spaces_of(session: AsyncSession, ids: Collection[UUID]) -> dict[UUID, UUID]:
    """The space of each thing that has one, whatever it is."""
    if not ids:
        return {}
    return {row[0]: row[1] for row in await session.execute(union_all(*_queries(ids)))}


async def _of_routines(session: AsyncSession, ids: Collection[UUID]) -> dict[UUID, UUID]:
    if not ids:
        return {}
    of = {f"routines.r{each.hex}": each for each in ids}
    rows = select(Routine.name, Routine.space_id).where(Routine.name.in_(of), Routine.space_id.is_not(None))
    return {of[name]: space_id for name, space_id in await session.execute(rows) if space_id is not None}


def _named(card: Decision) -> set[UUID]:
    if card.item_id is not None:
        return {card.item_id}
    arguments = (card.action or {}).get("arguments", {})
    said = next((each["space_id"] for each in (arguments, card.about or {}) if each.get("space_id")), None)
    if said is not None:
        return {UUID(said)}
    kept = f"{card.matter_key} {json.dumps([card.about, card.action])}"
    return {UUID(each) for each in _ID.findall(kept)}


async def about_of_cards(session: AsyncSession, cards: Sequence[Decision]) -> dict[UUID, About]:
    named = {card.id: _named(card) for card in cards}
    routines = {card.id: {UUID(each) for each in _ROUTINE.findall(card.matter_key)} for card in cards}
    spaces = await spaces_of(session, set().union(*named.values()))
    spaces |= await _of_routines(session, set().union(*routines.values()))
    return {
        card: frozenset(spaces[each] for each in ids | routines[card] if each in spaces) for card, ids in named.items()
    }


async def about_cards(session: AsyncSession, ids: Collection[UUID]) -> dict[UUID, About]:
    if not ids:
        return {}
    query = select(Decision).where(Decision.id.in_(ids)).execution_options(populate_existing=True)
    return await about_of_cards(session, (await session.execute(query)).scalars().all())
