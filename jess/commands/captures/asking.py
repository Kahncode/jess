"""
The questions about a capture (features §5): one card for each thing that isn't clear, and one for what came from outside.

Later leaves a card in the Inbox. However long it stays there, its item is a candidate, which no plan places.
"""

from collections.abc import Collection
from datetime import datetime, time, timedelta
from hashlib import sha256
from typing import Any, Self, override
from uuid import UUID, uuid7

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.calendars.days import zone_or_utc
from jess.commands.captures.placing import Placed, Placing
from jess.commands.captures.reading import Reading
from jess.commands.captures.views import CaptureState, Outcome, Source, get_capture, undone
from jess.commands.decisions.beside import CaptureBeside
from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import (
    ChooseAnswer,
    ChoosePayload,
    ConfirmAnswer,
    ConfirmPayload,
    Option,
    Template,
)
from jess.commands.decisions.views import DecisionState, DecisionView, database_now
from jess.commands.items.common import Preset
from jess.commands.layer import Command, CommandError, Done, NotFoundError
from jess.commands.planning.arriving import look_again
from jess.commands.wording import name_in_title
from jess.db.capture_models import Capture, CaptureThing
from jess.db.models import Decision, Item
from jess.db.source_models import SourceRow, SourceSegment

QUESTION, PROPOSALS = "captures.question", "captures.proposals"
_WHERE: dict[str, str] = {Source.MAIL: "this email", Source.FILE: "this file"}
_SHARED = "what you shared"
_THING, _CAPTURE = "capture_thing:", "capture:"
# A question is wanted within two days, and before the day its task is due
_WITHIN = timedelta(days=2)


class ThingNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such thing in what you added")


class AnsweredAlreadyError(CommandError):
    code = "answered_already"

    def __init__(self) -> None:
        super().__init__("This was settled already")


async def things_of(session: AsyncSession, capture_id: UUID, *outcomes: Outcome) -> list[CaptureThing]:
    query = select(CaptureThing).where(CaptureThing.capture_id == capture_id).order_by(CaptureThing.position)
    if outcomes:
        query = query.where(CaptureThing.outcome.in_(outcomes))
    return list((await session.execute(query.execution_options(populate_existing=True))).scalars())


async def get_thing(session: AsyncSession, thing_id: UUID) -> CaptureThing:
    """Locked until the transaction ends."""
    query = select(CaptureThing).where(CaptureThing.id == thing_id).with_for_update()
    found = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    if found is None:
        raise ThingNotFoundError
    return found


async def keep_thing(session: AsyncSession, capture: Capture, position: int, reading: Reading, placed: Placed) -> UUID:
    """Note what was found, and ask what isn't clear of it."""
    thing_id = uuid7()
    values = {"id": thing_id, "user_id": capture.user_id, "capture_id": capture.id, "position": position}
    values |= {"outcome": placed.outcome, "item_id": placed.item_id, "reading": reading.kept()}
    row = insert(CaptureThing).values(**values)
    await session.execute(row)
    await ask(session, thing_id, reading, placed)
    return thing_id


async def save_thing(session: AsyncSession, thing_id: UUID, reading: Reading, placed: Placed) -> None:
    changed = update(CaptureThing).where(CaptureThing.id == thing_id)
    await session.execute(changed.values(outcome=placed.outcome, item_id=placed.item_id, reading=reading.kept()))


async def ask(session: AsyncSession, thing_id: UUID, reading: Reading, placed: Placed, *, again: bool = False) -> None:
    """A card for each open question of a thing that waits for you: once, or `again` when its card was closed."""
    if placed.outcome not in {Outcome.ASKED, Outcome.UNSORTED}:
        return
    decide_by = await _decide_by(session, reading)
    for number, asked in enumerate(reading.questions):
        if asked.answered:
            continue
        options = [Option(key=str(key), label=each.label) for key, each in enumerate(asked.options)]
        card = RaiseDecision(
            kind=QUESTION,
            matter_key=f"{_THING}{thing_id}:{number}",
            payload=ChoosePayload(title=asked.title, options=options),
            item_id=placed.item_id,
            decide_by=decide_by,
            again=again,
        )
        await card.apply(session)


async def ask_again(session: AsyncSession, item_ids: Collection[UUID]) -> None:
    """In a command that opens these items again: a candidate is asked about again, or is a task when nothing is."""
    query = select(CaptureThing).where(
        CaptureThing.item_id.in_(item_ids), CaptureThing.outcome.in_((Outcome.ASKED, Outcome.UNSORTED))
    )
    things = list((await session.execute(query.order_by(CaptureThing.id))).scalars())
    for each in things:
        placed = Placed(Outcome(each.outcome), each.item_id)
        await ask(session, each.id, Reading.model_validate(each.reading), placed, again=True)
    # The item of a line sorted without it, as when you dropped it: nobody would sort it again
    ids = set(item_ids) - {each.item_id for each in things}
    left = select(Capture.item_id).where(Capture.item_id.in_(ids), Capture.state == CaptureState.SORTED, ~undone())
    settled = update(Item).where(Item.id.in_(left), Item.state == "candidate").values(state="active")
    for item_id in (await session.execute(settled.returning(Item.id))).scalars().all():
        await look_again(session, item_id)


async def _decide_by(session: AsyncSession, reading: Reading) -> datetime:
    now = await database_now(session)
    if reading.due is None:
        return now + _WITHIN
    due = datetime.combine(reading.due, time(), await zone_or_utc(session))
    return max(now, min(due, now + _WITHIN))


async def projects_of_news(session: AsyncSession, readings: Collection[Reading]) -> dict[UUID | None, UUID | None]:
    """Of each task news is about, the project it is in."""
    ids = {each.same_as for each in readings if each.same_as is not None}
    project = aliased(Item)
    query = select(Item.id, project.id).join(project, project.id == Item.parent_id)
    query = query.where(Item.id.in_(ids), project.preset == Preset.PROJECT)
    return {row[0]: row[1] for row in await session.execute(query)} if ids else {}


async def _source_of(session: AsyncSession, things: Collection[CaptureThing]) -> tuple[str, bool] | None:
    """
    The name of the source gone through they were said in, someone else's words, and whether it is a thread.

    None for a capture of its own words.
    """
    from jess.commands.sources.views import SourceKind  # noqa: PLC0415 - going through a source asks questions

    said = [each.source.segment_id for each in map(_reading_of, things) if each.source is not None]
    query = select(SourceRow.name, SourceRow.kind).join(SourceSegment, SourceSegment.source_id == SourceRow.id)
    found = (await session.execute(query.where(SourceSegment.id.in_(said)).limit(1))).one_or_none()
    return (name_in_title(found.name), found.kind == SourceKind.THREAD) if found and found.name.strip() else None


def _reading_of(thing: CaptureThing) -> Reading:
    return Reading.model_validate(thing.reading)


async def ask_to_add(session: AsyncSession, capture: Capture) -> None:
    """The one card for what is proposed and not answered yet; none once nothing is."""
    proposed = await things_of(session, capture.id, Outcome.PROPOSED)
    count = len(proposed)
    if not count:
        await _close(session, Decision.matter_key == f"{_CAPTURE}{capture.id}")
        return
    source = await _source_of(session, proposed)
    where = (
        f'"{source[0]}"' if source else "this picture" if capture.media_type else _WHERE.get(capture.source, _SHARED)
    )
    title = f"Keep this one from {where}?" if count == 1 else f"Keep these {count} from {where}?"
    payload = ConfirmPayload(title=title, yes_label="Keep it" if count == 1 else "Keep them all", no_label="Skip all")
    decide_by = await database_now(session) + _WITHIN
    card = RaiseDecision(
        kind=PROPOSALS,
        matter_key=f"{_CAPTURE}{capture.id}",
        # One more email of the thread may add as many as you answered
        material=sha256("".join(str(each.id) for each in proposed).encode()).hexdigest(),
        payload=payload,
        decide_by=decide_by,
    )
    await card.apply(session)


async def close_questions(session: AsyncSession, item_ids: Collection[UUID]) -> None:
    """In a command that finishes or drops these items: there is nothing left to ask about them."""
    await _close(session, Decision.item_id.in_(item_ids))


async def _close(session: AsyncSession, about: Any) -> None:  # noqa: ANN401 - a condition
    query = select(Decision).where(
        Decision.kind.in_((QUESTION, PROPOSALS)), Decision.state == DecisionState.OPEN, about
    )
    for row in (await session.execute(query.with_for_update())).scalars().all():
        await close(session, row, DecisionState.DISMISSED, None)


class AnswerThing(Command[None]):
    """Your answer about a thing: once nothing of it is left to ask, it becomes what you said."""

    command = "captures.answer"
    thing_id: UUID
    number: int
    option: int

    async def apply(self, session: AsyncSession) -> Done[None]:
        thing = await get_thing(session, self.thing_id)
        before = Reading.model_validate(thing.reading)
        if thing.outcome not in {Outcome.ASKED, Outcome.UNSORTED} or before.questions[self.number].answered:
            raise AnsweredAlreadyError
        capture = await get_capture(session, thing.capture_id)
        reading = before.answered(self.number, self.option, in_your_project=capture.project_id is not None)
        placing = Placing(session, capture, before=before)
        placed = await placing.place(reading, thing.item_id)
        await save_thing(session, thing.id, reading, placed)
        label = before.questions[self.number].options[self.option].label
        return Done(f"{before.questions[self.number].title} {label}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.captures.examples import example_asked  # noqa: PLC0415 - examples sort captures

        return cls(thing_id=await example_asked(session), number=0, option=0)


class _AboutACapture(DecisionKind):
    stays = True

    @override
    async def beside(self, session: AsyncSession, card: DecisionView) -> CaptureBeside | None:
        key = card.matter_key
        if key.startswith(_THING):
            query = select(CaptureThing).where(CaptureThing.id == _thing_of(key)[0])
            things = list((await session.execute(query)).scalars())
        else:
            things = await things_of(session, UUID(key.removeprefix(_CAPTURE)), Outcome.PROPOSED)
        if not things:
            return None
        capture = await get_capture(session, things[0].capture_id)
        readings = [_reading_of(each) for each in things]
        name, thread = await _source_of(session, things) or (None, False)
        there = await projects_of_news(session, readings)
        return CaptureBeside(
            capture_id=capture.id,
            outside=capture.outside,
            said=[each.said for each in readings],
            source=name,
            thread=thread,
            projects=len({each.project_id or there.get(each.same_as) for each in readings} - {None}),
        )


def _thing_of(matter_key: str) -> tuple[UUID, int]:
    thing_id, _, number = matter_key.removeprefix(_THING).partition(":")
    return UUID(thing_id), int(number)


class CaptureQuestion(_AboutACapture):
    name = QUESTION
    template = Template.CHOOSE

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        if not isinstance(answer, ChooseAnswer):
            return None
        thing_id, number = _thing_of(card.matter_key)
        return AnswerThing(thing_id=thing_id, number=number, option=int(answer.option))


class CaptureProposals(_AboutACapture):
    """A yes adds everything still proposed; a no leaves it all out."""

    name = PROPOSALS
    template = Template.CONFIRM

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        from jess.commands.captures.proposing import AcceptThings, SkipThings  # noqa: PLC0415 - they ask questions

        capture_id = UUID(card.matter_key.removeprefix(_CAPTURE))
        if isinstance(answer, ConfirmAnswer) and answer.confirmed:
            return AcceptThings(capture_id=capture_id, skipped_ids=answer.left_out or ())
        return SkipThings(capture_id=capture_id)


register_kind(CaptureQuestion())
register_kind(CaptureProposals())
