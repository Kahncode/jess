"""The source gone through that things of a capture were said in: a file, or a thread of emails (features §5b)."""

from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.reading import Reading
from jess.commands.decisions.thread import ThreadRead
from jess.commands.wording import name_in_title
from jess.db.capture_models import CaptureThing
from jess.db.source_models import SourceReview, SourceRow, SourceSegment


@dataclass(frozen=True)
class SaidIn:
    # Someone else's words
    name: str
    # Of emails, not a file
    thread: bool
    # The thread as it was last gone through
    read: ThreadRead | None


def reading_of(thing: CaptureThing) -> Reading:
    return Reading.model_validate(thing.reading)


async def source_of(session: AsyncSession, things: Collection[CaptureThing]) -> SaidIn | None:
    """None for a capture of its own words, and for a source without a name."""
    from jess.commands.sources.views import SourceKind  # noqa: PLC0415 - going through a source asks questions

    said = [each.source.segment_id for each in map(reading_of, things) if each.source is not None]
    query = (
        select(
            SourceRow.name,
            SourceRow.kind,
            SourceReview.thread_emails,
            SourceReview.thread_first_at,
            SourceReview.thread_last_at,
        )
        .join(SourceSegment, SourceSegment.source_id == SourceRow.id)
        .outerjoin(SourceReview, SourceReview.source_id == SourceRow.id)
        .where(SourceSegment.id.in_(said))
        .limit(1)
    )
    found = (await session.execute(query)).one_or_none()
    if found is None or not found.name.strip():
        return None
    read = None
    if found.thread_emails is not None:
        read = ThreadRead(emails=found.thread_emails, first_at=found.thread_first_at, last_at=found.thread_last_at)
    return SaidIn(name_in_title(found.name), found.kind == SourceKind.THREAD, read)
