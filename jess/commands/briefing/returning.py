"""
The return briefing (features §7b, §10): what needs you, what waited for you, and what happened while you were off.

Code picks and orders it, from the cards, the calendars and the journal, so it is whole without a model. It tells of the
spaces you are back in; what is about no space comes once everything was off.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from jess.commands.briefing.mail import answer_rows, mail_is_connected
from jess.commands.briefing.since import came_in, jess_did
from jess.commands.calendars.days import times_of
from jess.commands.day.finished import read_finished
from jess.commands.decisions.kinds import KINDS
from jess.commands.decisions.templates import PAYLOAD, Template
from jess.commands.decisions.views import DecisionState
from jess.commands.injection.origins import outside_items
from jess.commands.routines.away import last_return
from jess.commands.routines.kinds import NoSettings, PartKind, PartRow, RowLink, register_part
from jess.commands.routines.returning import Return
from jess.commands.scheduling.spans import Span
from jess.commands.time_off.about import About, about_of_cards
from jess.commands.time_off.away import read_away
from jess.commands.zones import zone_or_utc
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow, Connection
from jess.db.item_models import Item
from jess.db.mail_models import EmailRow
from jess.db.mail_sorting_models import SortedEmail
from jess.db.models import Decision
from jess.db.notification_models import NotificationKind
from jess.providers.events import Reply

_MOST = 10


@dataclass(frozen=True)
class _Back:
    told: Return
    # Everything was off at once: what is about no space waited too
    from_everything: bool

    def has(self, about: About) -> bool:
        return bool(about & self.told.spaces) if about else self.from_everything

    def of(self, space: InstrumentedAttribute[UUID] | InstrumentedAttribute[UUID | None]) -> ColumnElement[bool]:
        mine = space.in_(self.told.spaces)
        return or_(mine, space.is_(None)) if self.from_everything else mine


async def _back(session: AsyncSession, now: datetime) -> _Back | None:
    if (told := await last_return(session, now)) is None:
        return None
    everywhere = (await read_away(session, now)).spans()
    return _Back(told, any(each.starts_at < told.until and each.ends_at > told.since for each in everywhere))


async def _about_it(
    session: AsyncSession, back: _Back, wanted: ColumnElement[bool], order: ColumnElement
) -> list[Decision]:
    kinds = [each for each in KINDS if await mail_is_connected(session) or not each.startswith("mail.")]
    query = select(Decision).where(Decision.kind.in_(kinds), wanted).order_by(order, Decision.id)
    cards = (await session.execute(query.execution_options(populate_existing=True))).scalars().all()
    about = await about_of_cards(session, cards)
    return [each for each in cards if back.has(about[each.id])]


async def _open(session: AsyncSession, back: _Back, now: datetime) -> tuple[list[Decision], list[Decision]]:
    """Those that need you, by when, and those that only waited."""
    still = and_(Decision.state == DecisionState.OPEN, func.coalesce(Decision.expires_at > now, True))
    cards = await _about_it(session, back, still, Decision.decide_by.asc().nulls_last())
    pressing = [each for each in cards if each.decide_by or KINDS[each.kind].notifies is NotificationKind.FAILURE]
    return pressing, [each for each in cards if each not in pressing]


def _card_row(card: Decision, note: str | None, at: datetime | None) -> PartRow:
    # What it is about may be someone else's words
    title = PAYLOAD.validate_python(card.payload).title
    return PartRow(text=title, untrusted=True, note=note, at=at, link=RowLink(to="decision", id=str(card.id)))


def _cut(rows: Sequence[PartRow], where: str) -> list[PartRow]:
    more = len(rows) - _MOST
    said = [PartRow(text=f"And {more} more {where}", untrusted=False)] if more > 0 else []
    return [*rows[:_MOST], *said]


async def _invitations(session: AsyncSession, back: _Back, now: datetime) -> list[PartRow]:
    """Those still to come that nobody answered: Jess never does."""
    row, zone = CalendarEventRow, await zone_or_utc(session)
    query = (
        select(row)
        .join(CalendarRow, CalendarRow.id == row.calendar_id)
        .join(Connection, Connection.id == CalendarRow.connection_id)
        .where(row.reply == Reply.WAITING, back.of(Connection.space_id))
        .where(or_(row.ends_at > now, row.ends_on > now.astimezone(zone).date()))
    )
    found: dict[str, tuple[datetime, CalendarEventRow]] = {}
    for each in (await session.execute(query.order_by(row.id))).scalars():
        # Each date of a repeating one has the same: the first of them says it
        key, starts_at = each.series_id or each.uid or each.external_id, times_of(each, zone)[0]
        if key not in found or starts_at < found[key][0]:
            found[key] = starts_at, each
    return [
        PartRow(
            text=each.title,
            untrusted=True,
            note="An invitation to answer",
            at=each.starts_at,
            on=each.starts_on,
            link=RowLink(to="event", id=str(each.id)),
        )
        for _, each in sorted(found.values(), key=lambda one: (one[0], one[1].id))
    ]


async def needs_you(session: AsyncSession, _: NoSettings, now: datetime) -> list[PartRow]:
    if (back := await _back(session, now)) is None:
        return []
    pressing, _waited = await _open(session, back, now)
    cards = _cut(
        [_card_row(each, "By" if each.decide_by else None, each.decide_by) for each in pressing], "in the Inbox"
    )
    invitations = _cut(await _invitations(session, back, now), "in your calendar")
    emails = await answer_rows(session, back.told.since, back.of(Connection.space_id), _MOST)
    return [*cards, *invitations, *(each for each in emails if each.link not in [card.link for card in cards])]


async def waited(session: AsyncSession, _: NoSettings, now: datetime) -> list[PartRow]:
    """What was prepared and asked, then what expired: an approval nobody gave is a no, and nothing was done."""
    if (back := await _back(session, now)) is None:
        return []
    _pressing, cards = await _open(session, back, now)
    asks = Decision.template.in_([Template.APPROVE.value, Template.CONFIRM.value])
    over = and_(Decision.state.in_([DecisionState.EXPIRED, DecisionState.OPEN]), asks)
    meanwhile = and_(Decision.expires_at >= back.told.since, Decision.expires_at <= now)
    expired = await _about_it(session, back, and_(over, meanwhile), Decision.expires_at.asc())
    return [
        *_cut([_card_row(each, None, None) for each in cards], "in the Inbox"),
        *_cut([_card_row(each, "Expired, so I did nothing", each.expires_at) for each in expired], "in Activity"),
    ]


async def happened(session: AsyncSession, _: NoSettings, now: datetime) -> list[PartRow]:
    if (back := await _back(session, now)) is None:
        return []
    since = back.told.since
    return [
        *await _finished(session, back, now),
        *await jess_did(session, since, back.of),
        *await came_in(session, since, back.of),
        *await _sorted(session, back),
    ]


async def _finished(session: AsyncSession, back: _Back, now: datetime) -> list[PartRow]:
    """The tasks Jess finished by itself."""
    found = (await read_finished(session, Span(back.told.since, now))).by_item
    mine = {item_id: each for item_id, each in found.items() if each.by_jess}
    query = select(Item.id, Item.title).where(Item.id.in_(mine), back.of(Item.space_id))
    titles = dict((await session.execute(query)).all())
    outside = await outside_items(session, titles)
    rows = [
        PartRow(
            text=titles[each],
            untrusted=each in outside,
            note="Done by me",
            link=RowLink(to="item", id=str(each)),
            undo=mine[each].change_set_id,
        )
        for each in sorted(titles, key=lambda one: (mine[one].at, one))
    ]
    return _cut(rows, "in Activity")


async def _sorted(session: AsyncSession, back: _Back) -> list[PartRow]:
    query = select(func.count()).select_from(SortedEmail).join(EmailRow, EmailRow.id == SortedEmail.email_id)
    query = query.join(Connection, Connection.id == EmailRow.connection_id)
    query = query.where(SortedEmail.outcome == "sorted", EmailRow.at >= back.told.since, back.of(Connection.space_id))
    count = (await session.execute(query)).scalar_one()
    return [PartRow(text=f"{count} email{'' if count == 1 else 's'} sorted", untrusted=False)] if count else []


NEEDS_YOU = register_part(
    PartKind(
        "return.needs_you",
        "What needs you",
        NoSettings,
        needs_you,
        about="What to decide, the invitations and the messages to answer",
        counted=("needs you", "need you"),
    )
)
WAITED = register_part(
    PartKind(
        "return.waited",
        "What waited for you",
        NoSettings,
        waited,
        about="What I prepared or asked with no hurry, and what expired meanwhile",
        counted=("waited for you", "waited for you"),
        only_new=True,
    )
)
HAPPENED = register_part(
    PartKind(
        "return.happened",
        "What happened",
        NoSettings,
        happened,
        about="What I did, what came in and the mail I sorted",
    )
)
