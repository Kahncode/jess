"""A secret's uses (tech §6.1, D82): each one in a run is told in Activity, the others only say when it was last used."""

import uuid
from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import select

from jess.commands.secrets.inventory import list_secrets
from jess.commands.secrets.recording import record_secret_events
from jess.db.database import Database
from jess.db.models import ChangeSet, SecretUse
from shared.secrets_contract import SecretEvent, Used
from tests.secrets_service import HOST, RUN, SECRET_ID, FakeVault, added


async def test_uses_outside_a_run_only_move_last_used_and_each_one_in_a_run_is_told(
    database: Database, user_id: UUID
) -> None:
    """Such as the calendars' reads, every minute or two."""

    def use(seq: int, run: UUID | None = None) -> SecretEvent:
        at = datetime(2026, 12, 21, 10, seq, tzinfo=UTC)
        happened = Used(connection="openrouter", run=run, host=HOST)
        return SecretEvent(seq=seq, id=uuid.uuid7(), user=user_id, secret_id=SECRET_ID, at=at, happened=happened)

    in_run = [use(4, RUN), use(5, RUN)]
    vault = FakeVault([added(user_id), use(2), use(3), *in_run, use(6), use(7)])
    waited = []
    # The second pass finds the first one's events committed, and has the vault forget them all
    for _ in range(2):
        async with database.transaction(user_id=user_id) as session:
            await record_secret_events(session, vault)
        waited.append(len(vault.waiting))

    async with database.transaction(user_id=user_id) as session:
        uses = (await session.execute(select(SecretUse.id).order_by(SecretUse.used_at))).scalars().all()
        told = (await session.execute(select(ChangeSet.summary))).scalars().all()
        (secret,) = await list_secrets(session)
    assert (
        sorted(told)
        == ['Saved "OpenRouter key" in your vault'] + [f'Used "OpenRouter key" for openrouter, at {HOST}'] * 2
    )
    assert uses == [event.id for event in in_run]
    assert secret.last_used_at == datetime(2026, 12, 21, 10, 7, tzinfo=UTC)
    assert waited == [7, 0]


async def test_a_secret_used_only_outside_runs_keeps_its_last_use_when_a_pass_is_cut_short(
    database: Database, user_id: UUID
) -> None:
    vault = FakeVault([added(user_id)])
    for _ in range(2):
        async with database.transaction(user_id=user_id) as session:
            await record_secret_events(session, vault)
    at = datetime(2026, 12, 21, 10, 0, tzinfo=UTC)
    happened = Used(connection="openrouter", run=None, host=HOST)
    vault.waiting = [SecretEvent(seq=2, id=uuid.uuid7(), user=user_id, secret_id=SECRET_ID, at=at, happened=happened)]

    with pytest.raises(ConnectionError):
        await _cut_short(database, user_id, vault)
    async with database.transaction(user_id=user_id) as session:
        await record_secret_events(session, vault)

    async with database.transaction(user_id=user_id) as session:
        (secret,) = await list_secrets(session)
    assert secret.last_used_at == at


async def _cut_short(database: Database, user_id: UUID, vault: FakeVault) -> None:
    async with database.transaction(user_id=user_id) as session:
        await record_secret_events(session, vault)
        raise ConnectionError
