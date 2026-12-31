"""
What code makes of a look for work (features §9): nothing, a card, or the work itself when you allow its kind.

A new kind always asks, as no rule of yours is about it. A few cards are open at once: the next offers wait for room.
"""

from typing import Annotated, Self
from uuid import UUID, uuid7

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator
from sqlalchemy import delete, exists, func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.reading import Reading
from jess.commands.captures.views import Outcome
from jess.commands.decisions.effects import close
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.views import DecisionState
from jess.commands.followers import follow_tables
from jess.commands.item_work.commands import StartWork
from jess.commands.items.common import get_item, quoted
from jess.commands.items.create import example_item
from jess.commands.items.lifecycle import Complete
from jess.commands.layer import Command, Done
from jess.commands.work_offers.cards import ALLOW, OFFER, matter_of, offer_card
from jess.commands.work_offers.kinds import NamedKind, is_allowed, is_quiet, keep_kind
from jess.commands.work_offers.states import may_have_offers, of_offer, words_of_item
from jess.db.agent import agent_of
from jess.db.capture_models import CaptureThing
from jess.db.fencing import fence_of
from jess.db.item_work_models import ItemWork
from jess.db.models import Change, Decision, Item
from jess.db.user import require_user
from jess.db.work_offer_models import WorkKind, WorkOffer

MOST_OPEN = 3

# A few words on one line, with no link or mark of Markdown's
_PLAIN = r"^[^\n\r<>\[\]`]*$"
# After "Should I"
Does = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=_PLAIN)]
# After "I'd still ask before I"
Asks = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150, pattern=_PLAIN)]


class Offered(BaseModel):
    """What Jess would do, and which kind of work it is: one there is, or a new one."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    does: Does
    # None: there is nothing to ask
    asks_before: Asks | None = None
    kind_id: UUID | None = None
    new_kind: NamedKind | None = None

    @model_validator(mode="after")
    def _one_kind(self) -> Self:
        if (self.kind_id is None) == (self.new_kind is None):
            msg = "It is a kind there is, or a new one"
            raise ValueError(msg)
        return self


class OfferWork(Command[None]):
    """What a look at a task, or at what a source led to, ended with. It takes the place of what wasn't answered yet."""

    command = "work.offer"
    item_id: UUID | None = None
    thing_id: UUID | None = None
    # The space it is in, and its words as they were looked at
    space_id: UUID
    words: str = ""
    offer: Offered | None
    # Someone else's words were read
    outside: bool = False

    async def apply(self, session: AsyncSession) -> Done[None]:
        await _take_turns(session)
        for each in await _unanswered(session, of_offer(self.item_id, self.thing_id)):
            await _withdraw(session, each)
        kind = await self._kind(session) if await self._still_so(session) else None
        if self.offer is None or kind is None:
            await _nothing_in(session, self.thing_id)
            return Done("Looked for work to offer, and found none", None, space_id=self.space_id)
        fence = fence_of(session)
        values = {"id": uuid7(), "user_id": await require_user(session), "item_id": self.item_id}
        values |= {"thing_id": self.thing_id, "kind_id": kind.id, "run_id": None if fence is None else fence.run_id}
        given = self.offer.model_dump(include={"does", "asks_before"})
        await session.execute(insert(WorkOffer).values(**values, **given, state="waiting"))
        began = await fill_room(session)
        return Done(began or f"Thought of an offer: {self.offer.does}", None, space_id=self.space_id)

    async def _still_so(self, session: AsyncSession) -> bool:
        """The words are those that were looked at, and you haven't refused, nor given it to Jess, meanwhile."""
        if self.item_id is None:
            there = await session.scalar(select(CaptureThing).where(CaptureThing.id == self.thing_id))
            return there is not None and await found_may_have_offers(session, there)
        query = select(Item.id).where(Item.id == self.item_id, may_have_offers(), words_of_item() == self.words)
        return await session.scalar(query) is not None

    async def _kind(self, session: AsyncSession) -> WorkKind | None:
        """None: it was done here already, or isn't offered now, after your noes."""
        if self.offer is None:
            return None
        if self.offer.new_kind is not None:
            kind = await keep_kind(session, self.space_id, self.offer.new_kind, outside=self.outside)
        else:
            kind = await session.get(WorkKind, self.offer.kind_id, populate_existing=True)
        if kind is None or kind.space_id != self.space_id:
            return None
        done = exists().where(of_offer(self.item_id, self.thing_id), WorkOffer.kind_id == kind.id)
        if await session.scalar(select(done.where(WorkOffer.state.in_(("accepted", "began"))))):
            return None
        return kind if await is_allowed(session, kind) or not await is_quiet(session, kind.id) else None

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Renew the car insurance")
        words = (await session.scalars(select(words_of_item()).where(Item.id == item.id))).one()
        named = NamedKind(name="compare offers", belongs="Prices and conditions of something to buy or renew")
        offer = Offered(does="compare three insurers", asks_before="sign or pay anything", new_kind=named)
        return cls(item_id=item.id, space_id=item.space_id, words=words, offer=offer)


class CatchUpOffers(Command[None]):
    """The offers that waited, as far as there is room for them, or as you allow their kind since."""

    command = "work.catch_up"

    async def apply(self, session: AsyncSession) -> Done[None]:
        await _take_turns(session)
        await keep_in_step(session)
        return Done(await fill_room(session) or "Offered some work", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.layer import Actor, execute  # noqa: PLC0415 - for the example alone

        asked = [await OfferWork.example(session) for _ in range(MOST_OPEN + 1)]
        for each in asked:
            await execute(session, each, actor=Actor.YOU)
        assert asked[0].item_id is not None  # noqa: S101 - as its example has
        await execute(session, Complete(item_id=asked[0].item_id), actor=Actor.YOU)
        return cls()


async def _take_turns(session: AsyncSession) -> None:
    """Until the transaction ends: two looks at once never both fill the last place."""
    key = f"work.offers:{await require_user(session)}"
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key})


async def found_may_have_offers(session: AsyncSession, thing: CaptureThing) -> bool:
    """What a source led to is still only an offer, and the task it is about, if any, may have one."""
    same_as = Reading.model_validate(thing.reading).same_as
    if thing.outcome != Outcome.OFFERED or same_as is None:
        return thing.outcome == Outcome.OFFERED
    there = select(Item.id).where(Item.id == same_as)
    return await session.scalar(there) is None or await session.scalar(there.where(may_have_offers())) is not None


async def _unanswered(session: AsyncSession, *of: object) -> list[WorkOffer]:
    query = select(WorkOffer).where(WorkOffer.state.in_(("waiting", "open")), *of).order_by(WorkOffer.id)  # pyright: ignore[reportArgumentType] - conditions
    return list((await session.scalars(query.with_for_update().execution_options(populate_existing=True))).all())


async def is_unanswered(session: AsyncSession, item_id: UUID | None) -> bool:
    return bool(await _unanswered(session, WorkOffer.item_id == item_id))


async def _change(session: AsyncSession, offer: WorkOffer, **values: object) -> None:
    await session.execute(update(WorkOffer).where(WorkOffer.id == offer.id).values(**values))
    await session.refresh(offer)


async def _withdraw(session: AsyncSession, offer: WorkOffer) -> None:
    """There is nothing left to offer: no answer of yours."""
    await _change(session, offer, state="withdrawn")
    await _close_cards(session, Decision.matter_key == matter_of(offer.id))


async def _nothing_in(session: AsyncSession, thing_id: UUID | None) -> None:
    if thing_id is not None:
        nothing = update(CaptureThing).where(CaptureThing.id == thing_id, CaptureThing.outcome == Outcome.OFFERED)
        await session.execute(nothing.values(outcome=Outcome.NOTHING))


async def _close_cards(session: AsyncSession, *of: object, kind: str = OFFER) -> None:
    query = select(Decision).where(Decision.kind == kind, Decision.state == DecisionState.OPEN, *of)  # pyright: ignore[reportArgumentType] - conditions
    for card in (await session.scalars(query.with_for_update())).all():
        await close(session, card, DecisionState.DISMISSED, None)


async def has_room_to_fill(session: AsyncSession) -> bool:
    """Whether an offer that waits may be asked now, or begun."""
    kinds = select(WorkKind).where(WorkKind.id.in_(select(WorkOffer.kind_id).where(WorkOffer.state == "waiting")))
    room = await _room(session) > 0
    for kind in (await session.scalars(kinds)).all():
        if await is_allowed(session, kind) or (room and not await is_quiet(session, kind.id)):
            return True
    return False


async def _room(session: AsyncSession) -> int:
    return MOST_OPEN - (await session.scalars(select(func.count()).where(WorkOffer.state == "open"))).one()


async def fill_room(session: AsyncSession) -> str | None:
    """The oldest that wait first. What it began by itself, for Activity."""
    room = await _room(session)
    began: list[str] = []
    for offer in await _unanswered(session, WorkOffer.state == "waiting"):
        kind = await session.get(WorkKind, offer.kind_id, populate_existing=True)
        if kind is None:
            continue
        if await _was_taken_back(session, offer):
            await _withdraw(session, offer)
        elif await is_allowed(session, kind):
            await _change(session, offer, state="began")
            began.append(f"Started to {offer.does}, for {await begin(session, offer)}")
        elif room > 0 and not await is_quiet(session, kind.id):
            await RaiseDecision.model_validate(await offer_card(session, offer, kind)).apply(session)
            await _change(session, offer, state="open")
            room -= 1
    return ". ".join(began) or None


async def _was_taken_back(session: AsyncSession, offer: WorkOffer) -> bool:
    """It began by itself, and you undid that: it never does again."""
    began = select(Change.id).where(Change.table_name == WorkOffer.__tablename__, Change.row_id == offer.id)
    return await session.scalar(began.where(Change.after["state"].astext == "began").limit(1)) is not None


async def begin(session: AsyncSession, offer: WorkOffer) -> str:
    """Put Jess to work on it, once the offer says that it may: the task's name. Whose task it is doesn't change."""
    if offer.item_id is None:
        await _change(session, offer, item_id=await become_task(session, offer))
    assert offer.item_id is not None  # noqa: S101 - as above
    asked = offer.does[:1].upper() + offer.does[1:]
    work = StartWork(item_id=offer.item_id, asked=asked, offer_id=offer.id, thought_of_by=offer.run_id)
    await work.apply(session)
    return quoted((await get_item(session, offer.item_id)).title)


async def become_task(session: AsyncSession, offer: WorkOffer) -> UUID:
    """What a source led to: the task of yours it is about, or a new one of yours."""
    from jess.commands.captures.asking import get_thing, save_thing  # noqa: PLC0415 - sorting a capture uses offers
    from jess.commands.captures.placing import Placing  # noqa: PLC0415
    from jess.commands.captures.views import get_capture  # noqa: PLC0415

    assert offer.thing_id is not None  # noqa: S101 - a constraint
    thing = await get_thing(session, offer.thing_id)
    capture, reading = await get_capture(session, thing.capture_id), Reading.model_validate(thing.reading)
    placed = await Placing(session, capture).place(reading)
    await save_thing(session, thing.id, reading, placed)
    assert placed.item_id is not None  # noqa: S101 - a task, with nothing to ask of it
    return placed.item_id


async def keep_in_step(session: AsyncSession) -> None:
    """At the end of each change set that touches a task: an offer on one that is done, gone or Jess's is over."""
    if agent_of(session) is not None:
        return  # it can't read all of it: the worker's next pass does
    may = exists().where(Item.id == WorkOffer.item_id, may_have_offers())
    for offer in await _unanswered(session, WorkOffer.item_id.is_not(None), ~may):
        await _withdraw(session, offer)
    asked = exists().where(func.concat(OFFER, ":", WorkOffer.id) == Decision.matter_key, WorkOffer.state == "open")
    await _close_cards(session, ~asked)


async def forget_kinds(session: AsyncSession, space_id: UUID) -> None:
    """In the command that removes the space: its kinds go. What you refused on a task stays refused."""
    kinds = select(WorkKind.id).where(WorkKind.space_id == space_id)
    for offer in await _unanswered(session, WorkOffer.kind_id.in_(kinds)):
        await _withdraw(session, offer)
        await _nothing_in(session, offer.thing_id)
    await _close_cards(session, Decision.matter_key.startswith(f"{ALLOW}:{space_id}:", autoescape=True), kind=ALLOW)
    # The work under way goes on where the task went
    offers = select(WorkOffer.id).where(WorkOffer.kind_id.in_(kinds))
    await session.execute(update(ItemWork).where(ItemWork.offer_id.in_(offers)).values(offer_id=None))
    await session.execute(update(WorkOffer).where(WorkOffer.kind_id.in_(kinds)).values(kind_id=None))
    await session.execute(delete(WorkKind).where(WorkKind.space_id == space_id))


follow_tables({"items", "work_offers"}, keep_in_step)
