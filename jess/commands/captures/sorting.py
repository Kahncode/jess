"""
Sorting a capture: its readings carried out in one change set, so that Undo all takes back just that (D105).

Your own words are added at once. What came from outside is only proposed: the run that read it may run no other
command than `ProposeThings`, which adds nothing but new things of a kind you allowed.
"""

from collections.abc import Sequence
from typing import Any, Self
from uuid import UUID

from sqlalchemy import Uuid, cast, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.asking import ask_to_add, keep_thing
from jess.commands.captures.outside import adding_of
from jess.commands.captures.placing import Placed, Placing
from jess.commands.captures.reading import Reading, What
from jess.commands.captures.views import CaptureState, Outcome, get_capture
from jess.commands.items.common import OPEN_STATUSES
from jess.commands.layer import CHANGE_SET_SETTING, Command, CommandError, Done
from jess.commands.learning.trusting import adds_alone
from jess.commands.work_offers.states import look_at_found
from jess.db.capture_models import Capture
from jess.db.models import Item
from jess.db.user import require_user

_WORDS = (
    (Outcome.ADDED, "added {}"),
    (Outcome.MATCHED, "{} already there"),
    (Outcome.ASKED, "{} to ask about"),
    (Outcome.UNSORTED, "couldn't read {}"),
    (Outcome.PROPOSED, "found {}"),
    (Outcome.OFFERED, "{} I could work on"),
    (Outcome.NOTHING, "{} with nothing to do"),
)


# Of a source gone through: what these change is known, and you may allow each by its own kind (features §5b)
_OF_SOURCES = frozenset({"fact", "update"})


class NotToSortError(CommandError):
    code = "not_to_sort"

    def __init__(self) -> None:
        super().__init__("This was sorted already")


async def lock_sorting(session: AsyncSession) -> None:
    """One capture is sorted at a time, until the transaction ends: two that say the same thing never both add it."""
    key = f"captures.sort:{await require_user(session)}"
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key})


async def _to_sort(session: AsyncSession, capture_id: UUID, *, outside: bool) -> Capture:
    capture = await get_capture(session, capture_id, lock=True)
    if capture.state != CaptureState.TO_SORT or capture.outside is not outside:
        raise NotToSortError
    return capture


async def _sorted(session: AsyncSession, capture: Capture, outcomes: list[Outcome]) -> Done[None]:
    # Kept with the capture, so that what it did can be undone, and is known to be
    change_set_id = cast(func.current_setting(CHANGE_SET_SETTING), Uuid)
    values: dict[str, Any] = {"state": CaptureState.SORTED, "change_set_id": change_set_id, "working_until": None}
    forgotten = {"failure": None, "why": None, "next_try_at": None, "tries": 0}
    await session.execute(update(Capture).where(Capture.id == capture.id).values(**values, **forgotten))
    said = [words.format(outcomes.count(each)) for each, words in _WORDS if each in outcomes]
    return Done(f"Sorted what you added: {', '.join(said) or 'nothing in it'}", None, space_id=capture.space_id)


class SortCapture(Command[None]):
    """What you typed or said becomes tasks, notes and projects; what isn't clear, questions."""

    command = "captures.sort"
    capture_id: UUID
    readings: tuple[Reading, ...]
    # No model could read it: the readings are your words as they were
    unsorted: bool = False

    async def apply(self, session: AsyncSession) -> Done[None]:
        await lock_sorting(session)
        capture = await _to_sort(session, self.capture_id, outside=False)
        candidate = await self._candidate(session, capture)
        if capture.item_id is not None and candidate is None:
            # You finished or dropped the line meanwhile: that is what became of it
            return await _sorted(session, capture, [])
        placing, outcomes = Placing(session, capture), []
        for position, reading in enumerate(self.readings):
            # The line's own item is the first thing found in it that is one
            mine = candidate if reading.what is not What.NOTHING else None
            placed = await placing.place(reading, mine)
            candidate = None if mine is not None else candidate
            if self.unsorted:
                placed = Placed(Outcome.UNSORTED, placed.item_id)
            await keep_thing(session, capture, position, reading, placed)
            outcomes.append(placed.outcome)
        return await _sorted(session, capture, outcomes)

    @staticmethod
    async def _candidate(session: AsyncSession, capture: Capture) -> UUID | None:
        query = select(Item.id).where(
            Item.id == capture.item_id, Item.state == "candidate", Item.status.in_(OPEN_STATUSES)
        )
        return (await session.execute(query)).scalar_one_or_none()

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.captures.examples import example_sorting  # noqa: PLC0415 - examples sort captures

        capture_id, readings = await example_sorting(session)
        return cls(capture_id=capture_id, readings=readings)


async def propose(
    session: AsyncSession, capture: Capture, readings: Sequence[Reading], after: int = 0
) -> list[Outcome]:
    """
    In a command: keep what was found, `after` those kept before, and ask about it with the capture's one card.

    It adds only what is new, of a kind you allowed from that source in that space: code reads your rules here, whatever
    the run that calls it was told.
    """
    placing, outcomes = Placing(session, capture), []
    for position, reading in enumerate(readings, start=after):
        placed = Placed(_at_first(reading), None)
        if placed.outcome is Outcome.PROPOSED and (reading.kind in _OF_SOURCES or await placing.is_new(reading)):
            adding = await adding_of(session, capture, reading)
            if adding is not None and await adds_alone(session, adding):
                placed = await placing.place(reading)
        thing_id = await keep_thing(session, capture, position, reading, placed)
        if placed.outcome is Outcome.OFFERED:
            await look_at_found(session, thing_id)
        outcomes.append(placed.outcome)
    await ask_to_add(session, capture)
    return outcomes


def _at_first(reading: Reading) -> Outcome:
    if reading.what is What.NOTHING:
        return Outcome.NOTHING
    return Outcome.OFFERED if reading.offer else Outcome.PROPOSED


class ProposeThings(Command[None]):
    """What was found in outside material, for you to accept or leave out."""

    command = "captures.propose"
    capture_id: UUID
    readings: tuple[Reading, ...]

    async def apply(self, session: AsyncSession) -> Done[None]:
        await lock_sorting(session)
        capture = await _to_sort(session, self.capture_id, outside=True)
        return await _sorted(session, capture, await propose(session, capture, self.readings))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.captures.examples import example_proposing  # noqa: PLC0415 - examples sort captures

        capture_id, readings = await example_proposing(session)
        return cls(capture_id=capture_id, readings=readings)
