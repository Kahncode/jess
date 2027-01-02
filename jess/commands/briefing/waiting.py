"""Who you are waiting on, once it takes too long (features §13): until then, it isn't for the brief."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Status
from jess.commands.mail_follow_ups.standing import Stands, standing
from jess.commands.mail_replies.kept import draft_row
from jess.commands.mail_replies.offering import cards_of
from jess.commands.routines.kinds import NoSettings, PartKind, PartRow, RowLink, register_part
from jess.commands.time_off.away import off_now
from jess.commands.zones import zone_or_utc
from jess.db.connection_models import Connection
from jess.db.item_models import Item, WaitingOn
from jess.db.mail_follow_models import MailFollow
from jess.db.mail_models import EmailRow


async def waiting_too_long(session: AsyncSession, _: NoSettings, now: datetime) -> list[PartRow]:
    emails, said = await _on_emails(session, now)
    return [*emails, *await _on_tasks(session, now, said)]


async def _on_tasks(session: AsyncSession, now: datetime, said: set[UUID]) -> list[PartRow]:
    today = now.astimezone(await zone_or_utc(session)).date()
    query = (
        select(Item.id, WaitingOn.who, WaitingOn.what, WaitingOn.chase_on)
        .join(WaitingOn, WaitingOn.item_id == Item.id)
        .where(WaitingOn.closed_at.is_(None), WaitingOn.chase_on <= today, Item.status == Status.WAITING)
        .where(~Item.jess_paused, Item.id.not_in(said))
        .order_by(WaitingOn.chase_on, Item.id)
    )
    return [
        # Whom and for what may come from an email
        PartRow(text=f"{who}: {what}", untrusted=True, note="To chase since", on=on, link=_item(item_id))
        for item_id, who, what, on in await session.execute(query)
    ]


def _item(item_id: UUID) -> RowLink:
    return RowLink(to="item", id=str(item_id))


async def _on_emails(session: AsyncSession, now: datetime) -> tuple[list[PartRow], set[UUID]]:
    """And the tasks they are for: each is said once, with its follow-up when it is written."""
    zone, rows, said = await zone_or_utc(session), list[PartRow](), set[UUID]()
    query = select(MailFollow).join(Connection, Connection.id == MailFollow.connection_id)
    query = query.where(Connection.mail, Connection.account_id.is_not(None)).order_by(MailFollow.id)
    query = query.where(Connection.space_id.not_in(await off_now(session, now)))
    for follow in (await session.execute(query)).scalars().all():
        stands = await standing(session, follow, zone)
        draft = await draft_row(session, follow.draft_id) if follow.draft_id else None
        cards = await cards_of(session, draft, lock=False) if draft is not None and draft.state == "open" else []
        late = stands.stands is Stands.WAITING and stands.due is not None and stands.due <= now
        if not late and not (cards and stands.stands is Stands.SETTLED):
            continue
        if stands.item is not None:
            said.add(stands.item.id)
        text = f"{stands.wait.who}: {stands.wait.what}" if stands.wait is not None else _of(stands.sent)
        link = RowLink(to="decision", id=str(cards[0].id)) if cards else _item(stands.item.id) if stands.item else None
        note = "The follow-up is written. No answer since" if cards else "No answer since"
        rows.append(PartRow(text=text, untrusted=True, note=note, at=stands.since, link=link))
    return rows, said


def _of(sent: EmailRow | None) -> str:
    who = sent.to_addresses[0] if sent is not None and sent.to_addresses else "Someone"
    return f"{who}: {sent.subject}" if sent is not None and sent.subject else who


WAITING = register_part(
    PartKind(
        "brief.waiting",
        "Waiting on others",
        NoSettings,
        waiting_too_long,
        about="Who hasn't answered for longer than usual",
        only_new=True,
    )
)
