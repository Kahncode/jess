"""
What the `secrets` container says happened, recorded in the inventory and in Activity (tech §6.1).

`secrets` can't reach the database, and a change of the vault can't commit with a transaction here. So it keeps each
event until this has it: a request that changed a secret records at once, and the worker records what is left, such as
uses, or a change whose request was cut short. An event's id is its Activity entry's, so each is recorded once; the ones
of an earlier transaction are then forgotten in the vault.
"""

from datetime import UTC
from typing import Any
from uuid import UUID

from sqlalchemy import delete, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as insert_or_skip
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, record_entry
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.expiring import close_warning, warn_before
from jess.db.models import ChangeSet, Space
from jess.db.secret_models import SecretRow, SecretUse
from jess.db.user import require_user
from shared.core.logging import get_logger
from shared.secrets_contract import EVENTS_PAGE, Added, Removed, Replaced, SecretEvent, Used


async def record_secret_events(session: AsyncSession, client: SecretsClient) -> None:
    """Record, for the transaction's user and in order, every event not recorded yet."""
    user_id = await require_user(session)
    # Until the transaction ends: two of these take turns, so each sees what the other recorded
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('secret_events', 0))"))
    after, settled, new = 0, 0, False
    while True:
        page = await client.events(after)
        ids = [event.id for event in page]
        known = set((await session.execute(select(ChangeSet.id).where(ChangeSet.id.in_(ids)))).scalars())
        for event in page:
            if event.id not in known and event.user == user_id and not await _is_told(session, event):
                await _record(session, event)
                new = True
            elif not new:
                settled = event.seq
        if len(page) < EVENTS_PAGE:
            break
        after = page[-1].seq
    if settled:
        await client.forget_events(settled)


async def _is_told(session: AsyncSession, event: SecretEvent) -> bool:
    """
    Whether this use is one more of a day already told: outside a run, each secret's first use there of the day is.

    Such as the calendars', read every minute or two, which would bury everything else in Activity. Uses in a run are
    each recorded.
    """
    if not isinstance(event.happened, Used) or event.happened.run is not None:
        return False
    day = event.at.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    told = (
        select(SecretUse.id)
        .where(SecretUse.secret_id == event.secret_id, SecretUse.connection == event.happened.connection)
        .where(SecretUse.host == event.happened.host, SecretUse.run_id.is_(None), SecretUse.id != event.id)
        .where(SecretUse.used_at >= day, SecretUse.used_at <= event.at)
        .limit(1)
    )
    if (await session.execute(told)).first() is None:
        return False
    newer = SecretRow.last_used_at.is_(None) | (SecretRow.last_used_at < event.at)
    this = (SecretRow.id == event.secret_id) & newer
    await session.execute(update(SecretRow).where(this).values(last_used_at=event.at))
    return True


async def _record(session: AsyncSession, event: SecretEvent) -> None:
    happened, secret_id = event.happened, event.secret_id
    row = (await session.execute(select(SecretRow).where(SecretRow.id == secret_id))).scalar_one_or_none()
    name = f'"{row.name}"' if row else "a key"
    this = SecretRow.id == secret_id
    match happened:
        case Added():
            name = f'"{happened.secret.name}"'
            await _add(session, event, happened, known=row is not None)
            summary = f"Saved {name} in your vault"
        case Replaced():
            values: dict[str, Any] = {"saved_at": event.at, "expires_at": happened.expires_at}
            if happened.scopes is not None:
                values["scopes"] = happened.scopes
            await session.execute(update(SecretRow).where(this).values(**values))
            summary = f"Replaced {name} in your vault"
        case Removed():
            await session.execute(delete(SecretRow).where(this))
            summary = f"Deleted {name} from your vault"
        case Used():
            await session.execute(update(SecretRow).where(this).values(last_used_at=event.at))
            await _add_use(session, event, happened)
            summary = f"Used {name} for {happened.connection}, at {happened.host}"
    actor = Actor.JESS if isinstance(happened, Used) else Actor.YOU
    space_id = happened.secret.space_id if isinstance(happened, Added) else row.space_id if row else None
    await record_entry(session, actor=actor, summary=summary, space_id=space_id, entry_id=event.id)
    if row is not None and not isinstance(happened, Used):
        await close_warning(session, secret_id)
    expires_at = happened.secret.expires_at if isinstance(happened, Added) else None
    expires_at = happened.expires_at if isinstance(happened, Replaced) else expires_at
    if expires_at is not None:
        await warn_before(session, secret_id, expires_at)
    # Ids and what, never the name: enough to follow one in the logs
    get_logger().info("Recorded a secret's event", what=happened.what, id=str(secret_id))


async def _add(session: AsyncSession, event: SecretEvent, added: Added, *, known: bool) -> None:
    if known:  # a secret the vault had lost, under its own id (`jess.commands.secrets.reconnect`)
        # The backup bucket may be another one now, elsewhere
        places = {"allowed_hosts": added.secret.allowed_hosts, "get_again": added.secret.get_again}
        places["scopes"] = added.secret.scopes
        again = {"saved_at": event.at, "expires_at": added.secret.expires_at, **places}
        await session.execute(update(SecretRow).where(SecretRow.id == event.secret_id).values(**again))
        return
    values = added.secret.model_dump()
    values["space_id"] = await _known_space(session, added.secret.space_id)
    dates = {"created_at": event.at, "saved_at": event.at}
    await session.execute(insert(SecretRow).values(id=event.secret_id, user_id=event.user, **values, **dates))


async def _known_space(session: AsyncSession, space_id: UUID | None) -> UUID | None:
    """The space, unless it was removed meanwhile: the secret then belongs to every space."""
    return (await session.execute(select(Space.id).where(Space.id == space_id))).scalar_one_or_none()


async def _add_use(session: AsyncSession, event: SecretEvent, used: Used) -> None:
    """Once: after going back to a time, the uses are those of now, without the Activity entries since (tech §2.8)."""
    use = insert_or_skip(SecretUse).values(
        id=event.id,
        user_id=event.user,
        secret_id=event.secret_id,
        connection=used.connection,
        run_id=used.run,
        host=used.host,
        used_at=event.at,
    )
    await session.execute(use.on_conflict_do_nothing(index_elements=[SecretUse.id]))
