"""
The time of a task you do together came (features §9a, §22): its chat is opened, and you are told.

Its wake is the block's: the database writes it at the block's start, moves it with it, and it goes with it. What is no
longer so once it is claimed, or once the gate lets it through, tells you nothing.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.followers import follow_tables
from jess.commands.item_work.holding import HeldBy, read_known
from jess.commands.items.common import OPEN_STATUSES, Owner
from jess.commands.notifications.candidates import add_candidate
from jess.commands.notifications.passing import look_at
from jess.commands.notifications.settling import settle_together
from jess.commands.series import clock
from jess.db.models import Item, PlannedBlock
from jess.db.notification_models import NotificationKind
from jess.db.time_models import Wake
from jess.jobs import defer, job

# What "Less of this" on one covers: all of them
SORT = "together"


async def claim_together(session: AsyncSession, now: datetime, limit: int) -> int:
    """Claim the wakes of blocks that start: each queues the job that opens its chat, and goes. Return how many."""
    query = select(Wake.id, Wake.block_id, Wake.due_at)
    query = query.where(Wake.kind == "together", Wake.run_id.is_(None), Wake.due_at <= now).order_by(Wake.due_at)
    due = (await session.execute(query.limit(limit).with_for_update(skip_locked=True))).all()
    for _, block_id, due_at in due:
        await defer(session, together_came, block_id=str(block_id), starts_at=due_at.isoformat())
    if due:
        await session.execute(delete(Wake).where(Wake.id.in_([wake_id for wake_id, _, _ in due])))
    return len(due)


@job(name="together.came")
async def together_came(session: AsyncSession, block_id: str, starts_at: str) -> None:
    """Late, as when Jess was offline, it comes while the block lasts. Past it, the task slipped."""
    from jess.chat.together import open_at_its_time  # noqa: PLC0415 - the chats use the commands

    block = PlannedBlock
    query = select(Item, block.id).join(block, block.item_id == Item.id)
    query = query.where(block.id == UUID(block_id), block.starts_at == datetime.fromisoformat(starts_at))
    query = query.where(block.ends_at > clock.now(), Item.owner == Owner.TOGETHER, Item.status.in_(OPEN_STATUSES))
    found = (await session.execute(query.with_for_update(of=Item).execution_options(populate_existing=True))).first()
    if found is None:
        return
    item = found[0]
    if (await read_known(session, [item.id])).held_by(item.id) in {HeldBy.PAUSED, HeldBy.SPACE_PAUSED}:
        return
    opened = await open_at_its_time(session, item)
    values = {"kind": NotificationKind.TOGETHER.value, "sort": SORT, "title": f'Time for "{item.title}"'}
    values |= {"line": opened.line, "opens": f"/chats?open={opened.chat_id}"}
    now = clock.now()
    await add_candidate(session, f"together:{item.id}", f"{block_id}:{starts_at}", values, now)
    await look_at(session, now)


follow_tables({"blocks", "items"}, settle_together)
