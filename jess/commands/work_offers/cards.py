"""The offer's card (features §9), as code writes it from what Jess would do and the kind of work it is."""

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.reading import Reading
from jess.commands.decisions.task_work import OfferBeside, WorkTask
from jess.commands.decisions.templates import ChoosePayload, Option
from jess.commands.item_work.views import task_of
from jess.commands.items.common import Owner, get_item, quoted
from jess.commands.runs.cards import as_markdown
from jess.db.capture_models import CaptureThing
from jess.db.models import Space
from jess.db.work_offer_models import WorkKind, WorkOffer

OFFER = "work.offer"
# To stop asking for a kind
ALLOW = "work.allow"
DO, MINE, LEAVE = "do", "mine", "leave"
_ONLY_PREPARES = "I only prepare it: nothing is sent, bought or booked."


def matter_of(offer_id: UUID | str) -> str:
    return f"{OFFER}:{offer_id}"


def allow_matter(space_id: UUID, kind_id: UUID) -> str:
    return f"{ALLOW}:{space_id}:{kind_id}"


async def title_of(session: AsyncSession, offer: WorkOffer) -> str:
    """The task's name, or what the source calls it."""
    if offer.item_id is not None:
        return (await get_item(session, offer.item_id)).title
    return (await _reading(session, offer)).title


async def _reading(session: AsyncSession, offer: WorkOffer) -> Reading:
    """What was read of it in its source."""
    reading = await session.scalar(select(CaptureThing.reading).where(CaptureThing.id == offer.thing_id))
    return Reading.model_validate(reading)


async def offer_card(session: AsyncSession, offer: WorkOffer, kind: WorkKind) -> dict[str, Any]:
    """The arguments of the command that raises it, once."""
    space = (await session.scalars(select(Space.name).where(Space.id == kind.space_id))).one()
    after = f"I'd still ask before I {offer.asks_before}." if offer.asks_before else _ONLY_PREPARES
    payload = ChoosePayload(
        title=f"Should I {offer.does}?",
        line=as_markdown(f"For {quoted(await title_of(session, offer))}. {after}"),
        options=[
            Option(key=DO, label="Do it", suggested=True),
            Option(key=MINE, label="I'll do it myself"),
            Option(key=LEAVE, label="Not this one"),
        ],
        tick=f"Don't ask again to {kind.name}, in {space}",
    )
    return {"kind": OFFER, "matter_key": matter_of(offer.id), "payload": payload}


async def offer_beside(session: AsyncSession, offer: WorkOffer) -> OfferBeside | None:
    """None: its space was removed, which closes its card."""
    if offer.item_id is not None:
        task = await task_of(session, offer.item_id)
    else:
        named = select(Space.name).join(WorkKind, WorkKind.space_id == Space.id).where(WorkKind.id == offer.kind_id)
        if (space := await session.scalar(named)) is None:
            return None
        reading = await _reading(session, offer)
        task = WorkTask(item_id=None, title=reading.title, owner=Owner.YOU, due=reading.due, space=space)
    return OfferBeside(task=task, does=offer.does, asks_before=offer.asks_before)
