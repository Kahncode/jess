"""
Which threads are followed (`mail_follows`), and why: your label, an email of yours that asks, or a task that waits.

A row stays as long as one of these holds. How far each is comes from the emails themselves (`standing`).
"""

import uuid
from collections.abc import Collection, Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.mail_follow_models import MailFollow
from jess.db.user import require_user
from shared.mail_contract import MailLabel


async def follows(session: AsyncSession, connection_id: UUID | None = None) -> Sequence[MailFollow]:
    """Locked until the transaction ends: a read of the mailbox and a run may both look at them."""
    query = select(MailFollow).order_by(MailFollow.id).with_for_update()
    if connection_id is not None:
        query = query.where(MailFollow.connection_id == connection_id)
    return (await session.execute(query.execution_options(populate_existing=True))).scalars().all()


async def follow_of(session: AsyncSession, run_id: UUID) -> MailFollow | None:
    """The one a run writes the follow-up of."""
    return (await session.execute(select(MailFollow).where(MailFollow.run_id == run_id))).scalar_one_or_none()


async def set_follow(session: AsyncSession, follow_id: UUID, **values: object) -> None:
    await session.execute(update(MailFollow).where(MailFollow.id == follow_id).values(**values))


async def follow_thread(session: AsyncSession, connection_id: UUID, thread_id: str, **values: object) -> UUID:
    """Its row, made if there is none, with these values."""
    of = {"user_id": await require_user(session), "connection_id": connection_id, "thread_id": thread_id}
    new = insert(MailFollow).values(id=uuid.uuid7(), **of, **values)
    there = [MailFollow.connection_id, MailFollow.thread_id]
    again = new.on_conflict_do_update(index_elements=there, set_=values or {"thread_id": thread_id})
    return (await session.execute(again.returning(MailFollow.id))).scalar_one()


async def follow_address(session: AsyncSession, connection_id: UUID, address: str, wait_id: UUID) -> None:
    of = {"user_id": await require_user(session), "connection_id": connection_id}
    await session.execute(insert(MailFollow).values(id=uuid.uuid7(), **of, address=address, wait_id=wait_id))


async def unfollow(session: AsyncSession, ids: Collection[UUID]) -> None:
    await session.execute(delete(MailFollow).where(MailFollow.id.in_(ids)))


async def note_labels(
    session: AsyncSession, connection_id: UUID, labelled: dict[MailLabel, set[str]], now: datetime
) -> None:
    """The threads with your labels, as they are in the mailbox now. `manage` follows too."""
    wanted = {
        **dict.fromkeys(labelled[MailLabel.FOLLOW], MailLabel.FOLLOW),
        **dict.fromkeys(labelled[MailLabel.MANAGE], MailLabel.MANAGE),
    }
    query = select(MailFollow.thread_id, MailFollow.label)
    query = query.where(MailFollow.connection_id == connection_id, MailFollow.label.is_not(None))
    there = {thread_id: label for thread_id, label in (await session.execute(query)).all() if thread_id}
    for thread_id, label in wanted.items():
        if thread_id not in there:
            await follow_thread(session, connection_id, thread_id, label=label.value, labelled_at=now)
        elif there[thread_id] != label:
            await follow_thread(session, connection_id, thread_id, label=label.value)
    gone = MailFollow.connection_id == connection_id, MailFollow.thread_id.in_(there.keys() - wanted.keys())
    await session.execute(update(MailFollow).where(*gone).values(label=None, labelled_at=None))
