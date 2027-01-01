"""Which tasks work may be offered on, and in which words each was looked at (features §9)."""

from collections.abc import Sequence
from datetime import timedelta
from uuid import UUID, uuid7

from sqlalchemy import ColumnElement, String, cast, exists, func, literal, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import SQLCoreOperations

from jess.commands.items.common import OPEN_STATUSES, DoneKind, OriginKind, Owner, Preset, subtree
from jess.commands.series import clock
from jess.db.item_models import Item
from jess.db.item_work_models import ItemWork
from jess.db.slow_burn_models import SlowBurn
from jess.db.user import require_user
from jess.db.work_offer_models import WorkLook, WorkOffer

# How long the words of a task stay the same before it is looked at: you may still be writing it
SETTLED = timedelta(minutes=2)


def words_of_item() -> ColumnElement[str]:
    """The state of a task: its own words, and its space, where the kinds of work are. A new date or status is none."""
    return func.md5(func.concat_ws("\n", cast(Item.space_id, String), Item.title, Item.body))


def may_have_offers() -> ColumnElement[bool]:
    """
    A task of yours to do, that nobody works on for you, whose work you never refused and that you didn't leave alone.

    Nor a step Jess left for you: it is what only you can do.
    """
    refused = exists().where(WorkOffer.item_id == Item.id, WorkOffer.state == "refused").correlate(Item)
    going_on = exists().where(ItemWork.item_id == Item.id, ItemWork.state != "ended").correlate(Item)
    kept = (Item.state == "active") & Item.status.in_(OPEN_STATUSES)
    yours = (Item.preset == Preset.TASK) & (Item.done_kind == DoneKind.FINITE) & (Item.owner != Owner.JESS)
    left_alone = Item.id.in_(subtree(select(SlowBurn.item_id).where(SlowBurn.left_alone)))
    return kept & yours & (Item.origin_kind != OriginKind.JESS_LEFT) & ~refused & ~going_on & ~left_alone


def of_offer(item_id: UUID | None, thing_id: UUID | None) -> SQLCoreOperations[bool]:
    """The offers on this task, or about what was found in a source while it is no task."""
    return WorkOffer.item_id == item_id if item_id is not None else WorkOffer.thing_id == thing_id


async def look_at_never_got_to(session: AsyncSession, item_ids: Sequence[UUID]) -> None:
    """Tasks you never get to: the worker's next pass has each looked at again, in the words it was looked at before."""
    now = clock.now()
    tasks = select(func.uuidv7(), literal(await require_user(session)), Item.id, words_of_item())
    tasks = tasks.add_columns(func.now() - SETTLED, literal(now)).where(Item.id.in_(item_ids))
    adding = insert(WorkLook).from_select(["id", "user_id", "item_id", "words", "seen_at", "never_at"], tasks)
    new = {name: adding.excluded[name] for name in ("words", "seen_at", "never_at")}
    anew = {"run_id": None, "tries": 0, "again_at": None}
    await session.execute(adding.on_conflict_do_update(index_elements=["item_id"], set_=new | anew))


async def look_at_found(session: AsyncSession, thing_id: UUID) -> None:
    """In the command that keeps what a source led to: the worker's next pass has it looked at, once."""
    values = {"id": uuid7(), "user_id": await require_user(session), "thing_id": thing_id, "words": ""}
    await session.execute(insert(WorkLook).values(**values, seen_at=func.now() - SETTLED).on_conflict_do_nothing())


async def look_again_at_found(session: AsyncSession, thing_id: UUID | None) -> None:
    """It goes in another space now, where the kinds of work are others."""
    anew = {"run_id": None, "tries": 0, "again_at": None, "seen_at": func.now() - SETTLED}
    await session.execute(update(WorkLook).where(WorkLook.thing_id == thing_id).values(**anew))
