"""
What each run reached from the sandbox, recorded with the run for Show work (tech §1.4).

As for a secret's events (`jess.commands.secrets.recording`), `secrets` keeps each until an earlier transaction recorded
it here, so none is missed, whichever of the two stopped in between.
"""

from collections.abc import Awaitable, Callable
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.secrets.client import SecretsClient
from jess.db.run_models import RunReached
from jess.db.user import require_user
from shared.egress_contract import REACHED_PAGE

# What is to be done about requests just recorded, by their ids: for the part of Jess that ran what made them
type Follow = Callable[[AsyncSession, set[UUID]], Awaitable[None]]
_FOLLOWED: list[Follow] = []


def follow_reached[F: Follow](follow: F) -> F:
    """Have it called once for each batch, in the transaction that recorded it."""
    _FOLLOWED.append(follow)
    return follow


async def record_reached(session: AsyncSession, client: SecretsClient) -> None:
    """Record, for the transaction's user, every request of a run not recorded yet."""
    user_id = await require_user(session)
    # Until the transaction ends: two of these take turns, so each sees what the other recorded
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('run_reached', 0))"))
    recorded = set[UUID]()
    after, settled, new = 0, 0, False  # `settled`: up to where an earlier transaction recorded everything
    while page := await client.reached(after):
        rows = [
            {"id": each.id, "user_id": user_id, "run_id": each.run, "at": each.at, "status": each.status}
            | {"host": each.host, "method": each.method, "result": each.result.value}
            for each in page
            if each.user == user_id
        ]
        added = set[UUID]()
        if rows:
            once = insert(RunReached).values(rows).on_conflict_do_nothing(index_elements=[RunReached.id])
            added = set((await session.execute(once.returning(RunReached.id))).scalars())
        recorded |= added
        for each in page:
            new = new or each.id in added
            settled = settled if new else each.seq
        after = page[-1].seq
        if len(page) < REACHED_PAGE:
            break
    if recorded:
        for follow in _FOLLOWED:
            await follow(session, recorded)
    if settled:
        await client.forget_reached(settled)
