"""
Sending what the gate let through (tech §3.12), as one notification: to the devices with the app in front, or to all.

A device in front shows it in the app, over its stream (`jess.api.events`), and no other is pushed. Only `passing` calls
it: nothing else sends (an import contract in pyproject.toml).
"""

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.decisions.views import DecisionState
from jess.commands.layer import Actor, record_entry
from jess.commands.notifications.less import MOST_TOGETHER
from jess.commands.notifications.words import HIDDEN, last_of_today, title_and_body
from jess.commands.push.devices import push_devices
from jess.commands.push.sending import Notification, notify_device
from jess.db.access_tables import MAX_IDLE, SignInSession
from jess.db.database import data_root
from jess.db.models import Decision
from jess.db.notification_models import AppNotice, NotificationRow
from jess.db.push_models import PushSubscription
from jess.db.user import require_user

# A push service keeps it that long for a device that is off
_MATTERS_FOR = timedelta(hours=12)
_BODY = 400
_KEEP_NOTICES = timedelta(days=1)


async def send_out(
    session: AsyncSession, rows: Sequence[NotificationRow], now: datetime, zone: ZoneInfo, *, last: bool
) -> UUID | None:
    """Its entry in Activity. None: no device takes it. `last`: your daily limit allows no other today."""
    front = await _in_front(session)
    pushed = [] if front else await _pushed(session)
    if not front and not pushed:
        return None
    title, body = title_and_body(rows)
    more = await _waiting(session, rows, now, zone) if last else ""
    opens = rows[0].opens if len(rows) == 1 else "/inbox"
    less = [row.id for row in rows if row.sort is not None][:MOST_TOGETHER]
    shown = Notification(title=title, body=f"{body}\n{more}".strip()[:_BODY], opens=opens, less=less)
    for each in front:
        await _show(session, each, shown)
    if any(hidden for _, _, hidden in pushed):
        name = await assistant_name(session, data_root(session))
        nothing_said = Notification(title=name, body=f"{HIDDEN} {more}".strip(), opens=opens, less=less)
    else:
        nothing_said = shown
    for subscription_id, _, hidden in pushed:
        await notify_device(session, subscription_id, nothing_said if hidden else shown, now + _MATTERS_FOR)
    entry = await record_entry(session, actor=Actor.JESS, summary=f"Notified you: {title}")
    values = {"sent_at": now, "devices": [each for _, each, _ in pushed], "shown_on": front, "change_set_id": entry}
    sent = update(NotificationRow).where(NotificationRow.id.in_([row.id for row in rows]))
    await session.execute(sent.values(state="sent", look_at=None, **values))
    return entry


async def _in_front(session: AsyncSession) -> list[UUID]:
    query = select(SignInSession.id).where(
        SignInSession.in_front_until > func.now(), SignInSession.last_used_at > func.now() - MAX_IDLE
    )
    return list((await session.execute(query.order_by(SignInSession.id))).scalars())


async def _pushed(session: AsyncSession) -> list[tuple[UUID, UUID, bool]]:
    """Each device that takes them: its subscription, its session, and whether it hides the details."""
    query = (
        select(PushSubscription.id, SignInSession.id, SignInSession.hide_details)
        .join(SignInSession, SignInSession.id == PushSubscription.session_id)
        .where(PushSubscription.id.in_(await push_devices(session)))
        .order_by(PushSubscription.id)
    )
    return [(subscription, device, hidden) for subscription, device, hidden in await session.execute(query)]


async def _show(session: AsyncSession, device: UUID, shown: Notification) -> None:
    old = AppNotice.created_at < func.now() - _KEEP_NOTICES
    await session.execute(delete(AppNotice).where(old))
    ids = {"id": uuid.uuid7(), "user_id": await require_user(session), "session_id": device}
    await session.execute(insert(AppNotice).values(**ids, **shown.model_dump()))


async def _waiting(session: AsyncSession, rows: Sequence[NotificationRow], now: datetime, zone: ZoneInfo) -> str:
    """The other cards of the Inbox, and the first time one is to be decided by."""
    told = [row.decision_id for row in rows if row.decision_id is not None]
    ahead = func.min(Decision.decide_by).filter(Decision.decide_by > now)
    query = select(func.count(), ahead).where(
        Decision.state == DecisionState.OPEN,
        func.coalesce(Decision.expires_at > now, True),
        Decision.id.not_in(told),
    )
    waiting, first_by = (await session.execute(query)).one()
    return last_of_today(waiting, first_by, now, zone)
