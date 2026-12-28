"""What you do with the things found in a capture: accept or leave out what is proposed, change how one was read."""

from collections.abc import Sequence
from typing import Any, Self
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.asking import ask, ask_to_add, close_questions, get_thing, save_thing, things_of
from jess.commands.captures.outside import answered
from jess.commands.captures.placing import Placed, Placing
from jess.commands.captures.reading import Changes, Reading, What
from jess.commands.captures.sorting import lock_sorting
from jess.commands.captures.sourced import ready_for_facts
from jess.commands.captures.views import Outcome, get_capture
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import ItemClosedError, Preset, get_item
from jess.commands.items.labels import LabelItem
from jess.commands.items.lifecycle import Drop
from jess.commands.items.structure import ChangeParent
from jess.commands.items.waiting import SetAside
from jess.commands.layer import Command, CommandError, Done
from jess.commands.learning.answers import Answer
from jess.commands.learning.trusting import queue_offer
from jess.db.capture_models import Capture, CaptureThing


class NotProposedError(CommandError):
    code = "not_proposed"

    def __init__(self) -> None:
        super().__init__("This was accepted or left out already")


class WaitNeededError(CommandError):
    code = "wait_needed"

    def __init__(self) -> None:
        super().__init__("Say who you wait on, and for what")


class CantBecomeError(CommandError):
    code = "cant_become"

    def __init__(self) -> None:
        super().__init__("Open the task to change it into this")


class RememberedError(CommandError):
    code = "remembered"

    def __init__(self) -> None:
        super().__init__("Change this fact on its page")


async def _proposed(session: AsyncSession, capture_id: UUID, ids: tuple[UUID, ...] | None) -> list[CaptureThing]:
    """Those named, each still proposed, or all that are."""
    found = await things_of(session, capture_id, Outcome.PROPOSED)
    if ids is None:
        return found
    if set(ids) - {each.id for each in found}:
        raise NotProposedError
    return [each for each in found if each.id in ids]


class AcceptThings(Command[None]):
    """
    Add what is proposed, all of it or these: matched and placed as your own words are.

    `skipped_ids`: those left out in the same change, so that one undo takes back your whole answer.
    """

    command = "captures.accept"
    capture_id: UUID
    thing_ids: tuple[UUID, ...] | None = None
    skipped_ids: tuple[UUID, ...] = ()

    async def prepare(self, session: AsyncSession) -> None:
        things = await things_of(session, self.capture_id, Outcome.PROPOSED)
        await ready_for_facts(session, [Reading.model_validate(each.reading) for each in things])

    async def apply(self, session: AsyncSession) -> Done[None]:
        await lock_sorting(session)
        capture = await get_capture(session, self.capture_id, lock=True)
        skipped = await _proposed(session, capture.id, self.skipped_ids)
        await _leave_out(session, capture, skipped)
        things = await _proposed(session, capture.id, self.thing_ids)
        placing, kinds = Placing(session, capture), set()
        for thing in things:
            reading = Reading.model_validate(thing.reading)
            kinds.add(await answered(session, capture, thing, Answer.ACCEPTED))
            placed = await placing.place(reading)
            await save_thing(session, thing.id, reading, placed)
            await ask(session, thing.id, reading, placed)
        await ask_to_add(session, capture)
        await queue_offer(session, {each for each in kinds if each is not None})
        return Done(f"Accepted {_things(len(things))}", None, space_id=capture.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.captures.examples import example_proposed  # noqa: PLC0415 - examples sort captures

        return cls(capture_id=await example_proposed(session))


async def _leave_out(session: AsyncSession, capture: Capture, things: Sequence[CaptureThing]) -> None:
    for thing in things:
        await answered(session, capture, thing, Answer.REFUSED)
        await save_thing(session, thing.id, Reading.model_validate(thing.reading), Placed(Outcome.SKIPPED, None))


class SkipThings(Command[None]):
    """Leave out what is proposed, all of it or these."""

    command = "captures.skip"
    capture_id: UUID
    thing_ids: tuple[UUID, ...] | None = None

    async def apply(self, session: AsyncSession) -> Done[None]:
        capture = await get_capture(session, self.capture_id, lock=True)
        things = await _proposed(session, capture.id, self.thing_ids)
        await _leave_out(session, capture, things)
        await ask_to_add(session, capture)
        return Done(f"Left out {_things(len(things))}", None, space_id=capture.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.captures.examples import example_proposed  # noqa: PLC0415 - examples sort captures

        return cls(capture_id=await example_proposed(session))


def _things(count: int) -> str:
    return "one thing" if count == 1 else f"{count} things"


class ChangeThing(Command[None]):
    """
    Change how a thing was read. One proposed stays proposed; one asked about is settled by it.

    Of one that was there already, `same_as` given as null says that it is another: it is added.
    """

    command = "captures.change_thing"
    thing_id: UUID
    changes: Changes

    async def prepare(self, session: AsyncSession) -> None:
        thing = await get_thing(session, self.thing_id)
        await ready_for_facts(session, [Reading.model_validate(thing.reading)])

    async def apply(self, session: AsyncSession) -> Done[None]:
        await lock_sorting(session)
        thing = await get_thing(session, self.thing_id)
        capture = await get_capture(session, thing.capture_id)
        before = Reading.model_validate(thing.reading)
        reading, placed = before.changed(self.changes), Placed(Outcome(thing.outcome), thing.item_id)
        if reading.what is What.WAITING and reading.wait is None:
            raise WaitNeededError
        await answered(session, capture, thing, Answer.CHANGED)
        placing = Placing(session, capture, before=before)
        another = "same_as" in self.changes.model_fields_set and self.changes.same_as is None
        match placed.outcome:
            case Outcome.SKIPPED | Outcome.NOTHING:
                placed = await placing.place(reading.settled())
                reading = reading.settled()
            case Outcome.ASKED | Outcome.UNSORTED:
                assert thing.item_id is not None  # noqa: S101 - a constraint
                await close_questions(session, (thing.item_id,))
                reading = reading.settled()
                placed = await placing.place(reading, thing.item_id)
            case Outcome.MATCHED if another:
                placed = await placing.place(reading)
            case Outcome.ADDED | Outcome.MATCHED:
                assert thing.item_id is not None  # noqa: S101 - a constraint
                await self._change_item(session, thing.item_id)
            case Outcome.REMEMBERED:
                raise RememberedError
            case Outcome.PROPOSED:
                pass
        await save_thing(session, thing.id, reading, placed)
        return Done(f'Changed "{reading.title}"', None, space_id=capture.space_id)

    async def _change_item(self, session: AsyncSession, item_id: UUID) -> None:
        """Its item, as your page of it does."""
        item = await get_item(session, item_id)
        if item.status in {"done", "dropped"}:
            raise ItemClosedError(item)
        given = self.changes.model_fields_set
        if self.changes.what in {What.WAITING, What.NOTE} or given & {
            "new_project",
            "same_as",
            "for_this_week",
            "wait",
        }:
            raise CantBecomeError
        fields = ("title", "owner", "due", "estimate_min", "mode")
        values: dict[str, Any] = {name: getattr(self.changes, name) for name in fields if name in given}
        if self.changes.what in {What.TASK, What.PROJECT}:
            values["preset"] = Preset.PROJECT if self.changes.what is What.PROJECT else Preset.TASK
            values["status"] = "not_started" if item.status == "paused" else item.status
        if values.get("status") not in {None, "not_started", "planned", "in_progress"}:
            del values["status"]
        if values:
            await ChangeItem(item_id=item_id, **values).apply(session)
        if "project_id" in given:
            await ChangeParent(item_id=item_id, parent_id=self.changes.project_id).apply(session)
        for label_id in self.changes.label_ids or ():
            await LabelItem(item_id=item_id, label_id=label_id).apply(session)
        if self.changes.what is What.SOMEDAY:
            await SetAside(item_id=item_id).apply(session)
        elif self.changes.what is What.NOTHING:
            await Drop(item_id=item_id).apply(session)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.captures.examples import example_asked  # noqa: PLC0415 - examples sort captures

        changes = Changes(title="Call Marc about the lease", estimate_min=15)
        return cls(thing_id=await example_asked(session), changes=changes)
