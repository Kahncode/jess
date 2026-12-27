"""
Removing an account (tech §5.1): its sign-in, its app's client and the copy of its events, in one step.

The secrets go first: without the vault nothing is removed, and a removal cut short after them leaves an account that
isn't signed in, to remove again. Nothing is asked of the provider, where everything stays.
"""

from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.accounts.new_home import ask_new_home
from jess.commands.calendars.jess_calendar import holds_jess_calendar
from jess.commands.calendars.syncing import wait_for_syncs
from jess.commands.connections.commands import RecordProblem, RemoveConnection
from jess.commands.connections.incidents import close_cards
from jess.commands.connections.views import read_row, vault_name
from jess.commands.layer import Actor, execute
from jess.commands.mail.opening import wait_for_look_back, wait_for_mail
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.recording import record_secret_events
from jess.db.pause import refuse_while_read_only
from jess.db.secret_models import SecretRow
from jess.db.user import require_user
from jess.providers.problems import Problem


class RemovedAccount(BaseModel):
    # It held the Jess calendar
    held_jess_calendar: bool
    # A card in the Inbox asks which account gets a new one
    asks_where: bool


async def remove_account(session: AsyncSession, client: SecretsClient, connection_id: UUID) -> RemovedAccount:
    await refuse_while_read_only(session)
    # A sync under way would write its calendars back
    await wait_for_syncs(session, [connection_id])
    await wait_for_mail(session, connection_id)
    await wait_for_look_back(session, connection_id)
    row = await read_row(session, connection_id)
    held, name = await holds_jess_calendar(session, connection_id), vault_name(row)
    await client.forget_account(await require_user(session), name)
    await record_secret_events(session, client)
    # Those a lost vault no longer had
    await session.execute(delete(SecretRow).where(SecretRow.connection == name))
    # Before it goes, so that undoing the removal brings back an account that knows it isn't signed in
    problem = RecordProblem(connection_id=connection_id, problem=Problem.NOT_SIGNED_IN)
    await execute(session, problem, actor=Actor.SYSTEM)
    await execute(session, RemoveConnection(connection_id=connection_id), actor=Actor.YOU)
    await close_cards(session, connection_id, row.name)
    return RemovedAccount(held_jess_calendar=held, asks_where=await ask_new_home(session))
