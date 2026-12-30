"""
The reconnect checklist (tech §2.8, level 4; §6.1): the secrets the vault lost, until each is back.

The inventory outlives the vault. When the vault can't be opened, or a new one was started without the old, the worker
marks each secret it no longer holds (`follow_vault`): `missing_since`, then `back_at` once its new value passed a test
call (`try_secret`). Until then whatever needs it waits: a routine declares it with `needs_secret`.

The part of Jess that adds a kind of secret registers its test call with `register_test`, once, at import. A secret
with none can't be ticked off: it stays on the checklist, and what needs it waits.
"""

from collections.abc import Awaitable, Callable
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.layer import Actor, CommandError, record_entry
from jess.commands.runs.registry import Need
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.inventory import SecretView, read_secret
from jess.commands.secrets.reached import record_reached
from jess.commands.secrets.recording import record_secret_events
from jess.commands.secrets.refusals import VaultCannotOpenError
from jess.db.secret_models import SecretRow
from jess.db.user import require_user

# One request with the secret, through the broker: whether the service took it
type SecretTest = Callable[[SecretsClient, UUID, SecretView], Awaitable[bool]]

TESTS: dict[str, SecretTest] = {}
_WAITING = SecretRow.missing_since.is_not(None) & SecretRow.back_at.is_(None)


class NoTestError(CommandError):
    code = "no_test"

    def __init__(self) -> None:
        super().__init__("Nothing here can test this key, so what needs it still waits")


class KeyRefusedError(CommandError):
    status = 422
    code = "key_refused"

    def __init__(self) -> None:
        super().__init__("The service refused this key, so what needs it still waits")


def register_test(connection: str, test: SecretTest) -> None:
    """
    The test call of a connection's secrets, or, with a provider's name, of all its accounts'. Again is harmless.

    An account's connection is named after its provider: `google:<id>`.
    """
    if TESTS.setdefault(connection, test) is not test:
        msg = f"Two test calls for {connection}"
        raise ValueError(msg)


def needs_secret(connection: str, what: str) -> Need:
    """A routine's need of a connection's secrets, `what` in plain words: all there, none waiting to be back."""

    async def present(session: AsyncSession) -> bool:
        waiting = (await session.execute(select(_WAITING).where(SecretRow.connection == connection))).scalars().all()
        return bool(waiting) and not any(waiting)

    return Need(what=what, present=present, connection=connection)


async def lost_secret(session: AsyncSession, connection: str, scope: str | None = None) -> UUID | None:
    """
    The connection's secret that waits to be back, for a setup of its own to bring it back under its id.

    `scope`: of the one with this scope, when a connection has several.
    """
    statement = select(SecretRow.id).where(SecretRow.connection == connection, _WAITING)
    if scope is not None:
        statement = statement.where(SecretRow.scopes.contains([scope]))
    return (await session.execute(statement.order_by(SecretRow.id).limit(1))).scalar_one_or_none()


async def follow_vault(session: AsyncSession, client: SecretsClient) -> bool:
    """Record what happened in the vault, then mark what it lost. Whether it opens; raises when it doesn't answer."""
    # Before the vault is asked: a secret added meanwhile is never taken for a lost one
    known = set((await session.execute(select(SecretRow.id))).scalars())
    try:
        held = {each.id: each.saved_at for each in await client.held(await require_user(session))}
    except VaultCannotOpenError:
        opens, held = False, {}
    else:
        opens = True
        await record_secret_events(session, client)
        await record_reached(session, client)
    statement = select(SecretRow).execution_options(populate_existing=True).with_for_update()
    rows = [row for row in (await session.execute(statement)).scalars() if row.id in known]
    waiting = [row for row in rows if row.missing_since is not None and row.back_at is None]
    lost = [row for row in rows if row.id not in held and row not in waiting]
    # Held with the value it had before it went missing: the old vault opens again, with its key found
    found = [row for row in waiting if row.id in held and row.missing_since and held[row.id] <= row.missing_since]
    if lost and not waiting:
        # A new checklist: what an earlier one ticked off isn't on it
        await _mark(session, rows, missing=False)
    await _mark(session, lost, missing=True)
    await _mark(session, found, missing=False)
    if lost:
        what = "a key" if len(lost) == 1 else f"{len(lost)} keys"
        why = "I no longer have" if opens else "I can't open my vault, which held"
        await record_entry(session, actor=Actor.JESS, summary=f"{why} {what}: Settings, Connections brings them back")
    if found:
        await record_entry(session, actor=Actor.JESS, summary="My vault opens again, with the keys it held")
    return opens


async def _mark(session: AsyncSession, rows: list[SecretRow], *, missing: bool) -> None:
    since = await database_now(session) if missing and rows else None
    ids = [row.id for row in rows]
    statement = update(SecretRow).where(SecretRow.id.in_(ids)).values(missing_since=since, back_at=None)
    await session.execute(statement)


async def try_secret(session: AsyncSession, client: SecretsClient, secret_id: UUID) -> SecretView:
    """Try a secret that was missing, with one request: it is back once the service takes it."""
    secret = await read_secret(session, secret_id)
    if not secret.waiting:
        return secret
    test = TESTS.get(secret.connection.partition(":")[0])
    if test is None:
        raise NoTestError
    if not await test(client, await require_user(session), secret):
        raise KeyRefusedError
    await bring_back(session, secret)
    return await read_secret(session, secret_id)


async def bring_back(session: AsyncSession, secret: SecretView) -> None:
    """Its service took it."""
    await session.execute(
        update(SecretRow).where(SecretRow.id == secret.id, _WAITING).values(back_at=await database_now(session))
    )
    summary = f'Tried "{secret.name}": it works again'
    await record_entry(session, actor=Actor.JESS, summary=summary, space_id=secret.space_id)


async def forget_lost(session: AsyncSession, secret_id: UUID) -> None:
    """Take a deleted secret off the inventory when the vault, which lost it, has no removal to tell."""
    statement = delete(SecretRow).where(SecretRow.id == secret_id, _WAITING).returning(SecretRow.name)
    if (name := (await session.execute(statement)).scalar_one_or_none()) is not None:
        await record_entry(session, actor=Actor.YOU, summary=f'Took "{name}" off the keys to bring back')
