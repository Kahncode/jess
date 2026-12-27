"""What Automations says of the threads followed: one line each, until it is answered or asked again."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.mail_follow_ups.standing import Stands, standing
from jess.db.connection_models import Connection
from jess.db.mail_follow_models import MailFollow
from jess.db.mail_models import EmailRow

_LISTED = {Stands.WAITING, Stands.HELD}


@dataclass(frozen=True)
class Followed:
    id: UUID
    name: str
    # Before the name: "Someone answers"
    said: str
    due: datetime | None
    held: bool
    item_id: UUID | None
    space_id: UUID


async def list_followed(session: AsyncSession) -> list[Followed]:
    query = select(MailFollow, Connection.space_id).join(Connection, Connection.id == MailFollow.connection_id)
    zone, found = await zone_or_utc(session), list[Followed]()
    for follow, space_id in (await session.execute(query.order_by(MailFollow.id))).all():
        stands = await standing(session, follow, zone)
        if stands.stands not in _LISTED:
            continue
        who, what = await _named(session, follow)
        if stands.wait is not None and stands.item is not None:
            who, what = stands.wait.who, stands.item.title
            space_id = stands.item.space_id  # noqa: PLW2901 - the task's own
        said = f"{who} answers"
        found.append(
            Followed(
                id=follow.id,
                name=what or f"When {said}",
                said=f"{said} “{what}”" if what else said,
                due=stands.due,
                held=stands.stands is Stands.HELD,
                item_id=stands.item.id if stands.item else None,
                space_id=space_id,
            )
        )
    return found


async def _named(session: AsyncSession, follow: MailFollow) -> tuple[str, str]:
    """Whom an answer is waited from, and its subject: perhaps someone else's words."""
    query = select(EmailRow).where(EmailRow.connection_id == follow.connection_id)
    query = query.where(EmailRow.thread_id == follow.thread_id, EmailRow.sent).order_by(EmailRow.at.desc()).limit(1)
    email = (await session.execute(query)).scalar_one_or_none()
    if email is None:
        return "someone", ""
    return (email.to_addresses[0] if email.to_addresses else "someone"), email.subject
