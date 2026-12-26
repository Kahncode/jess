"""What becomes of a capture whose text seemed to give Jess orders, once you answered its card (features §18)."""

from collections.abc import Collection
from typing import Any
from uuid import UUID

from sqlalchemy import Uuid, cast, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.queueing import HELD_BACK, queue_sorting
from jess.commands.captures.views import CaptureState
from jess.commands.injection.checked import digest_of
from jess.commands.layer import CHANGE_SET_SETTING
from jess.db.capture_models import Capture

_FORGOTTEN: dict[str, Any] = {"failure": None, "why": None, "next_try_at": None, "tries": 0}


async def _held(session: AsyncSession, digests: Collection[str]) -> list[UUID]:
    """The same text may have been shared more than once."""
    query = select(Capture).where(Capture.state == CaptureState.TO_SORT, Capture.failure == HELD_BACK.code)
    rows = (await session.execute(query.order_by(Capture.id).with_for_update())).scalars().all()
    return [each.id for each in rows if each.text is not None and digest_of(each.text) in digests]


async def sort_held(session: AsyncSession, digests: Collection[str]) -> None:
    """Read it anyway."""
    for capture_id in await _held(session, digests):
        await session.execute(update(Capture).where(Capture.id == capture_id).values(**_FORGOTTEN))
        await queue_sorting(session, capture_id)


async def leave_out(session: AsyncSession, digests: Collection[str]) -> None:
    """Ignore it, in a command: sorted, with nothing in it. Undone, it is there to try again."""
    change_set_id = cast(func.current_setting(CHANGE_SET_SETTING), Uuid)
    left = update(Capture).where(Capture.id.in_(await _held(session, digests)))
    await session.execute(left.values(state=CaptureState.SORTED, change_set_id=change_set_id, **_FORGOTTEN))
