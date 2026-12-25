"""
After signing in again (tech §5.1): Jess finds its calendar, reads what changed meanwhile, and says if it may plan.

Nothing is deleted or made twice: the sync goes on from the saved token, and the Jess calendar is looked for only in the
account that held it.
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.jess_calendar import JessCalendarSetup, holds_jess_calendar, set_up_jess_calendar
from jess.commands.calendars.syncing import sync_accounts, wait_for_syncs
from jess.commands.connections.reading import ProblemView, try_connection
from jess.commands.connections.views import ConnectionView, read_connection
from jess.commands.secrets.accounts import account_label
from jess.commands.secrets.client import SecretsClient
from jess.db.connection_models import Connection, ConnectionRead
from jess.providers.problems import Problem


class CaughtUp(BaseModel):
    connection: ConnectionView
    # What still stops the account, None once it is read
    problem: ProblemView | None
    # What became of the Jess calendar, None when this account doesn't hold it
    jess_calendar: JessCalendarSetup | None = None
    # How many events changed since the sign-in ended
    changed: int = 0
    # The calendars of this account that can't be read, by name
    unread: list[str] = []
    # The other accounts that can't be read: planning waits for them
    waits_for: list[str] = []


async def catch_up(session: AsyncSession, client: SecretsClient, connection_id: UUID, now: datetime) -> CaughtUp:
    # Before the account's row is written: a sync holds this lock, then writes the row
    await wait_for_syncs(session, [connection_id])
    problem = await try_connection(session, client, connection_id)
    if problem is not None:
        return CaughtUp(connection=await read_connection(session, connection_id), problem=problem)
    unread = await sync_accounts(session, client, [connection_id], now)
    found = await holds_jess_calendar(session, connection_id)
    jess = await set_up_jess_calendar(session, client, connection_id) if found else None
    changed = select(ConnectionRead.changed).where(ConnectionRead.connection_id == connection_id)
    connection = await read_connection(session, connection_id)
    stopped = connection.problem or next((each.problem for each in unread if each.calendar is None), None)
    return CaughtUp(
        connection=connection,
        problem=ProblemView(problem=Problem(stopped)) if stopped else None,
        jess_calendar=jess,
        changed=(await session.execute(changed)).scalar_one_or_none() or 0,
        unread=[each.calendar for each in unread if each.calendar is not None],
        waits_for=await _others_broken(session, connection_id),
    )


async def _others_broken(session: AsyncSession, connection_id: UUID) -> list[str]:
    query = select(Connection).where(
        Connection.id != connection_id, Connection.account_id.is_not(None), Connection.problem.is_not(None)
    )
    rows = (await session.execute(query.order_by(Connection.created_at, Connection.id))).scalars()
    return [account_label(row.provider, row.kind) for row in rows]
