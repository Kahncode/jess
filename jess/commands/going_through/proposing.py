"""
What was found in a source, on its one card (features §5b): nothing is added before your yes, but what you allowed.

The command keeps, in one transaction, the topics as segments and each thing beside those its capture had. A thread's
capture is the one its emails' tasks are proposed on, so there is never a second card.
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from hashlib import sha256
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.asking import things_of
from jess.commands.captures.matching import alike
from jess.commands.captures.reading import Reading, Said, What
from jess.commands.captures.sorting import lock_sorting, propose
from jess.commands.captures.sourced import ready_for_facts
from jess.commands.captures.views import CaptureState, Outcome, Source, get_capture
from jess.commands.decisions.thread import ThreadRead
from jess.commands.effects.emails import ThreadRef
from jess.commands.going_through.offering import close_offer
from jess.commands.going_through.starting import find_review, gone_through
from jess.commands.going_through.steps import Kind
from jess.commands.items.create import example_item
from jess.commands.layer import Command, CommandError, Done
from jess.commands.mail_sorting.proposing import capture_of_thread
from jess.commands.sources.views import SourceKind, SourceState, get_source
from jess.commands.wording import key_of
from jess.db.capture_models import Capture, CaptureThing
from jess.db.source_models import SourceReview, SourceRow, SourceSegment
from jess.db.user import require_user


class _Kept(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class NewSegment(_Kept):
    """A passage as it is from now on. Of a thread, where its words are, and the excerpt alone."""

    id: UUID
    label: str
    start: Annotated[int, Field(ge=0)]
    end: int
    text: str
    part: str | None = None
    digest: str | None = None
    summary: str | None = None
    kind: Kind | None = None
    project_id: UUID | None = None
    person_id: UUID | None = None


class NotWaitingError(CommandError):
    code = "not_waiting"

    def __init__(self) -> None:
        super().__init__("This was gone through already")


class ProposeTopics(Command[None]):
    """What a source gone through says, for you to keep or skip."""

    command = "sources.propose"
    source_id: UUID
    segments: tuple[NewSegment, ...]
    readings: tuple[Reading, ...]
    # The emails of the thread gone through by now
    emails: tuple[str, ...] = ()
    # The thread as it was read; None leaves what the last run read
    read: ThreadRead | None = None

    async def prepare(self, session: AsyncSession) -> None:
        await ready_for_facts(session, self.readings)

    async def apply(self, session: AsyncSession) -> Done[None]:
        await lock_sorting(session)
        source = await get_source(session, self.source_id, lock=True)
        review = await find_review(session, source.id, lock=True)
        if review is None or review.state == "done":
            raise NotWaitingError
        await self._cut(session, source)
        capture = await _capture_of(session, source, review)
        there = await things_of(session, capture.id)
        new = _not_there(self.readings, there)
        await _take_place(session, there, new)
        after = max((each.position for each in there), default=-1) + 1
        outcomes = await propose(session, capture, new, after)
        await session.execute(
            update(SourceReview).where(SourceReview.source_id == source.id).values(capture_id=capture.id)
        )
        await gone_through(session, review, list(self.emails), self.read)
        if source.kind == SourceKind.THREAD and source.connection_id is not None and source.external_id is not None:
            await close_offer(session, ThreadRef(connection_id=source.connection_id, thread_id=source.external_id))
        found = sum(each is not Outcome.NOTHING for each in outcomes)
        return Done(f"Went through a source: found {found}", None, space_id=source.space_id)

    async def _cut(self, session: AsyncSession, source: SourceRow) -> None:
        """Those of a text kept here are cut again by topic; the topics of one only linked come after those it had."""
        after = 0
        if source.storage == "reference":
            query = select(SourceSegment.position).where(SourceSegment.source_id == source.id)
            after = max((await session.execute(query)).scalars(), default=-1) + 1
        else:
            await session.execute(delete(SourceSegment).where(SourceSegment.source_id == source.id))
        shared = {"user_id": source.user_id, "source_id": source.id}
        rows = [
            shared | each.model_dump(exclude={"kind"}) | {"classification": each.kind, "position": position}
            for position, each in enumerate(self.segments, start=after)
        ]
        if rows:
            await session.execute(insert(SourceSegment), rows)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(**await _example(session))


def _not_there(readings: Sequence[Reading], there: Sequence[CaptureThing]) -> list[Reading]:
    """What this source had proposed under the same title isn't asked again, unless it is news of a task there is."""
    kept = [(each.outcome, Reading.model_validate(each.reading)) for each in there]
    settled = {key_of(each.title) for outcome, each in kept if each.source is not None or outcome == Outcome.SKIPPED}
    return [
        each
        for each in readings
        if each.what is What.NOTHING or each.kind == "update" or key_of(each.title) not in settled
    ]


async def _take_place(session: AsyncSession, there: Sequence[CaptureThing], new: Sequence[Reading]) -> None:
    """A task the sorting of the mail had found, still on the card, goes when the whole thread gives it better."""
    titles = [each.title for each in new if each.what is not What.NOTHING]
    for each in there:
        old = Reading.model_validate(each.reading)
        waits = each.outcome == Outcome.PROPOSED and old.source is None and not old.yours
        if waits and any(alike(old.title, title) for title in titles):
            await session.execute(delete(CaptureThing).where(CaptureThing.id == each.id))


async def _capture_of(session: AsyncSession, source: SourceRow, review: SourceReview) -> Capture:
    """The one it had; else that of its thread's emails, or of the file as you added it; else a new one."""
    found = review.capture_id
    if found is None and source.kind == SourceKind.THREAD:
        assert source.connection_id is not None  # noqa: S101 - a constraint
        found = await capture_of_thread(session, source.connection_id, source.external_id or "")
    elif found is None:
        added = select(Capture.id).where(Capture.source_id == source.id).order_by(Capture.id.desc()).limit(1)
        found = (await session.execute(added)).scalar_one_or_none()
    if found is None:
        found = uuid.uuid7()
        by_kind = {SourceKind.THREAD: Source.MAIL, SourceKind.MEETING: Source.MEETING}
        kind = by_kind.get(SourceKind(source.kind), Source.FILE)
        values = {"source": kind, "outside": True, "state": CaptureState.SORTED, "space_id": source.space_id}
        user_id = await require_user(session)
        await session.execute(insert(Capture).values(id=found, user_id=user_id, source_id=source.id, **values))
    return await get_capture(session, found, lock=True)


async def _example(session: AsyncSession) -> dict[str, Any]:
    item, user_id, source_id = await example_item(session, "Pay the deposit"), await require_user(session), uuid.uuid7()
    words = "The deposit is due on Friday."
    row = {"id": source_id, "user_id": user_id, "sha256": sha256(source_id.bytes).hexdigest(), "name": "notes.txt"}
    row |= {"media_type": "text/plain", "size_bytes": len(words), "state": SourceState.READY}
    await session.execute(insert(SourceRow).values(**row, occurred_at=datetime(2027, 1, 4, tzinfo=UTC)))
    await session.execute(insert(SourceReview).values(source_id=source_id, user_id=user_id, state="waiting"))
    segment = NewSegment(id=uuid.uuid7(), label="", start=0, end=len(words), text=words, kind=Kind.YOUR_TASK)
    said = Said(segment_id=segment.id, by="Ada, in notes.txt")
    reading = Reading(said=words, what=What.TASK, title="Pay the deposit", same_as=item.id, source=said)
    return {"source_id": source_id, "segments": (segment,), "readings": (reading,)}
