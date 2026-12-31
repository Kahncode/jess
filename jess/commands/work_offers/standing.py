"""Whether an offer still stands (features §9): its task may have it, in the words and the space that were looked at."""

from uuid import UUID

from sqlalchemy import ColumnElement, Uuid, cast, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.reading import Reading
from jess.commands.captures.views import Outcome, get_capture
from jess.commands.work_offers.states import may_have_offers, words_of_item
from jess.db.capture_models import CaptureThing
from jess.db.models import Change, ChangeSet, Item
from jess.db.work_offer_models import WorkKind, WorkOffer


def _task_of_offer() -> ColumnElement[UUID | None]:
    """Its task, or the one that what a source led to is about, if any."""
    same_as = cast(CaptureThing.reading["same_as"].astext, Uuid)
    about = select(same_as).where(CaptureThing.id == WorkOffer.thing_id).correlate(WorkOffer)
    return func.coalesce(WorkOffer.item_id, about.scalar_subquery())


def is_over() -> ColumnElement[bool]:
    """Its task is done, set aside, Jess's or refused meanwhile. One that is gone holds back nothing of a source."""
    there = exists().where(Item.id == _task_of_offer())
    return there & ~exists().where(Item.id == _task_of_offer(), may_have_offers())


def as_looked_at() -> ColumnElement[bool]:
    """Its task has the words and the space it was thought of for. Otherwise it waits for the look at the new ones."""
    same = exists().where(Item.id == WorkOffer.item_id, words_of_item() == WorkOffer.words)
    return or_(WorkOffer.item_id.is_(None), same)


async def found_may_have_offers(session: AsyncSession, thing: CaptureThing) -> bool:
    """What a source led to is still only an offer, and the task it is about, if any, may have one."""
    if thing.outcome != Outcome.OFFERED or (same_as := await task_it_is(session, thing.id)) is None:
        return thing.outcome == Outcome.OFFERED
    return await session.scalar(select(Item.id).where(Item.id == same_as, may_have_offers())) is not None


async def task_it_is(session: AsyncSession, thing_id: UUID | None) -> UUID | None:
    """The task there is that something found in a source is about."""
    reading = await session.scalar(select(CaptureThing.reading).where(CaptureThing.id == thing_id))
    same_as = None if reading is None else Reading.model_validate(reading).same_as
    return None if same_as is None else await session.scalar(select(Item.id).where(Item.id == same_as))


async def is_elsewhere(session: AsyncSession, offer: WorkOffer, kind: WorkKind) -> bool:
    """What a source led to goes in another space now than that of the kind it was offered as."""
    from jess.commands.captures.placing import Placing  # noqa: PLC0415 - sorting a capture uses offers

    if offer.item_id is not None:
        return False  # `as_looked_at` tells
    thing = (await session.scalars(select(CaptureThing).where(CaptureThing.id == offer.thing_id))).one()
    placing = Placing(session, await get_capture(session, thing.capture_id))
    return await placing.space_of(Reading.model_validate(thing.reading)) != kind.space_id


async def was_taken_back(session: AsyncSession, offer: WorkOffer) -> bool:
    """Work on its task began by itself, and you undid that: none does again. The undone offer may be gone."""
    task_id = offer.item_id or await task_it_is(session, offer.thing_id)
    of_task = select(WorkOffer.id).where(WorkOffer.item_id == task_id)
    began = select(Change.id).join(ChangeSet, ChangeSet.undoes == Change.change_set_id)
    began = began.where(Change.table_name == WorkOffer.__tablename__, Change.after["state"].astext == "began")
    its = or_(Change.row_id == offer.id, Change.row_id.in_(of_task), Change.after["item_id"].astext == str(task_id))
    return await session.scalar(began.where(its).limit(1)) is not None
