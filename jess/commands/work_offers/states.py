"""Which tasks work may be offered on, and in which words each was looked at (features §9)."""

from datetime import timedelta
from uuid import UUID, uuid7

from sqlalchemy import ColumnElement, String, cast, exists, func, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import SQLCoreOperations

from jess.commands.items.common import OPEN_STATUSES, DoneKind, Owner, Preset
from jess.db.item_models import Item
from jess.db.item_work_models import ItemWork
from jess.db.user import require_user
from jess.db.work_offer_models import WorkLook, WorkOffer

# How long the words of a task stay the same before it is looked at: you may still be writing it
SETTLED = timedelta(minutes=2)


def words_of_item() -> ColumnElement[str]:
    """The state of a task: its own words, and its space, where the kinds of work are. A new date or status is none."""
    return func.md5(func.concat_ws("\n", cast(Item.space_id, String), Item.title, Item.body))


def may_have_offers() -> ColumnElement[bool]:
    """A task of yours to do, that nobody works on for you and whose work you never refused."""
    refused = exists().where(WorkOffer.item_id == Item.id, WorkOffer.state == "refused").correlate(Item)
    going_on = exists().where(ItemWork.item_id == Item.id, ItemWork.state != "ended").correlate(Item)
    kept = (Item.state == "active") & Item.status.in_(OPEN_STATUSES)
    yours = (Item.preset == Preset.TASK) & (Item.done_kind == DoneKind.FINITE) & (Item.owner != Owner.JESS)
    return kept & yours & ~refused & ~going_on


def of_offer(item_id: UUID | None, thing_id: UUID | None) -> SQLCoreOperations[bool]:
    """The offers on this task, or about what was found in a source while it is no task."""
    return WorkOffer.item_id == item_id if item_id is not None else WorkOffer.thing_id == thing_id


async def look_at_found(session: AsyncSession, thing_id: UUID) -> None:
    """In the command that keeps what a source led to: the worker's next pass has it looked at, once."""
    values = {"id": uuid7(), "user_id": await require_user(session), "thing_id": thing_id, "words": ""}
    await session.execute(insert(WorkLook).values(**values, seen_at=func.now() - SETTLED).on_conflict_do_nothing())


async def look_again_at_found(session: AsyncSession, thing_id: UUID | None) -> None:
    """It goes in another space now, where the kinds of work are others."""
    anew = {"run_id": None, "tries": 0, "again_at": None, "seen_at": func.now() - SETTLED}
    await session.execute(update(WorkLook).where(WorkLook.thing_id == thing_id).values(**anew))
