"""
The change marker of the routines that read mail (tech §3.1): unchanged since a run that worked, the next is skipped.

It is each mailbox's place in the provider's history, which moves with any change there. A mailbox that can't be read,
or wasn't lately, can't tell: the routine then runs.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.runs.registry import Source
from jess.commands.series import clock
from jess.db.calendar_reads import FRESH
from jess.db.connection_models import Connection
from jess.db.mail_models import Mailbox


async def mail_marker(session: AsyncSession) -> str | None:
    """None when it can't tell, or there is no mailbox."""
    query = (
        select(Connection.id, Connection.problem, Mailbox.problem, Mailbox.position, Mailbox.complete_at)
        .outerjoin(Mailbox, Mailbox.connection_id == Connection.id)
        .where(Connection.mail)
        .order_by(Connection.id)
    )
    told: list[str] = []
    for connection_id, account_problem, problem, position, complete_at in (await session.execute(query)).all():
        if account_problem or problem or complete_at is None or complete_at < clock.now() - FRESH:
            return None
        told.append(f"{connection_id}:{position}")
    return " ".join(told) or None


MAIL_CHANGES = Source(name="mail", marker=mail_marker)
