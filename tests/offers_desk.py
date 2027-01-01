"""Work Jess offers on your tasks: what the model says of each, the worker's passes, and your answers."""

from typing import Any
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Owner
from jess.commands.layer import Actor, execute
from jess.commands.spaces import CreateSpace
from jess.commands.work_offers.kinds import NamedKind
from jess.commands.work_offers.looking import look_for_work
from jess.commands.work_offers.offering import Offered, OfferWork
from jess.commands.work_offers.states import words_of_item
from jess.db.item_models import Item
from tests.chat_desk import ChatDesk
from tests.fake_openrouter import Reply, calls
from tests.task_desk import cards, given
from tests.work_desk import answer, found, work

OFFER, ALLOW = "work.offer", "work.allow"
COMPARE = {"name": "compare offers", "belongs": "Prices and conditions of what there is to choose from"}


def offers(does: str = "compare three insurers", **more: Any) -> Reply:  # noqa: ANN401
    """Of a new kind, unless `kind` is the short name of one there is."""
    kind = {} if "kind" in more else {"new_kind": COMPARE}
    return calls("final_result", offer={"does": does, "asks_before": "sign or pay for anything", **kind, **more})


def nothing() -> Reply:
    return calls("final_result", offer=None)


async def new_space(desk: ChatDesk, name: str) -> UUID:
    async with desk.work.transaction() as session:
        return (await execute(session, CreateSpace(name=name), actor=Actor.YOU)).value.id


async def settled(session: AsyncSession) -> None:
    """The words of every task stayed the same for a while, then a pass."""
    await look_for_work(session)
    await session.execute(text("UPDATE work_looks SET seen_at = seen_at - interval '1 hour'"))
    await look_for_work(session)


async def looked(desk: ChatDesk) -> None:
    """With the looks it started."""
    async with desk.work.transaction() as session:
        await settled(session)
    await work(desk)


async def yours(desk: ChatDesk, title: str, space_id: UUID, *says: Reply | int, **more: Any) -> UUID:  # noqa: ANN401
    """A task of yours, looked at, for which the model says `says`."""
    item_id = await given(desk, title, owner=Owner.YOU, space_id=space_id, **more)
    desk.outside.answers = list(says)
    await looked(desk)
    return item_id


async def without_a_model(desk: ChatDesk, title: str, space_id: UUID, does: str = "compare what there is") -> UUID:
    """The same, as if a look had said that: for tests of what code makes of many."""
    item_id = await given(desk, title, owner=Owner.YOU, space_id=space_id)
    async with desk.work.transaction() as session:
        words = (await session.scalars(select(words_of_item()).where(Item.id == item_id))).one()
        offer = Offered(does=does, new_kind=NamedKind(**COMPARE))
        await execute(
            session, OfferWork(item_id=item_id, space_id=space_id, words=words, offer=offer), actor=Actor.JESS
        )
    return item_id


async def offered(desk: ChatDesk, kind: str = OFFER) -> list[dict[str, Any]]:
    return [each for each in await cards(desk) if each["kind"] == kind]


async def say(desk: ChatDesk, option: str, **more: Any) -> None:  # noqa: ANN401
    """To the only offer there is."""
    (card,) = await offered(desk)
    await answer(desk, card, option=option, **more)


async def levels(desk: ChatDesk) -> list[tuple[Any, ...]]:
    return await found(desk, "SELECT action, space_id, level FROM trust_rules")


async def works(desk: ChatDesk) -> list[tuple[Any, ...]]:
    query = (
        "SELECT i.title, i.owner, w.prepares, w.asked FROM item_work w JOIN items i ON i.id = w.item_id ORDER BY w.id"
    )
    return await found(desk, query)
