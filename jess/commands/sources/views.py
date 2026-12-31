"""A source as the API and the tools show it, and reading them (tech §2.9)."""

from collections.abc import Collection
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import NotFoundError
from jess.db.connection_models import Connection
from jess.db.source_models import SourceLink, SourceReview, SourceRow, SourceSegment
from jess.providers.registry import thread_page
from shared.sign_in_contract import Provider

MOST_LISTED = 200
MOST_PASSAGES = 100


class SourceKind(StrEnum):
    DOCUMENT = "document"
    PHOTO = "photo"
    RECORDING = "recording"
    # Of emails: only linked, its text stays in the mailbox
    THREAD = "thread"
    # The notes of a meeting: copied, or only linked, as you chose for where they are
    MEETING = "meeting"


class SourceState(StrEnum):
    # Its text is still to be read
    WAITING = "waiting"
    # It couldn't be: `why` says so, and `next_try_at` when it goes again by itself
    FAILED = "failed"
    # Its text is read, and waits to be checked for orders to Jess
    TO_CHECK = "to_check"
    # It can be found
    READY = "ready"
    # Kept, but of a kind Jess can't read yet
    UNREADABLE = "unreadable"


class SourceView(BaseModel):
    id: UUID
    kind: SourceKind
    name: str
    # From its content, whatever its name says
    media_type: str
    size_bytes: int
    space_id: UUID | None
    state: SourceState
    # A code, and the same in words
    failure: str | None
    why: str | None
    # None with a failure: only Try now tries again
    next_try_at: datetime | None
    created_at: datetime
    # Its text stays where it is, and only excerpts are kept: a thread, or a meeting's notes in a Drive
    linked: bool


class PassageView(BaseModel):
    id: UUID
    # From 0, in the order of the text
    position: int
    # Where it is, as in "Page 3"
    label: str
    # The characters it spans in the whole text
    start: int
    end: int
    text: str


class GoingThroughView(BaseModel):
    """The going through of a source, by its topics."""

    model_config = ConfigDict(from_attributes=True)
    state: Literal["waiting", "failed", "done"]
    failure: str | None
    why: str | None
    next_try_at: datetime | None
    # The one whose card shows what was found: `/api/captures/{id}/review`
    capture_id: UUID | None


class SourceText(SourceView):
    """A source with some of its passages."""

    # None: nobody asked, or its text isn't read yet
    going_through: GoingThroughView | None

    # A thread's page in its mailbox, or that of notes which are only linked. None for a file, and once its account is
    # removed
    link: str | None
    # Of one that is only linked, such as a thread, whose text stays in the mailbox, the excerpts kept
    passages: list[PassageView]
    # The position to ask from for the rest; None: there is no more
    next_position: int | None


class SourceFile(BaseModel):
    """A source as a tool names it: its name and its reason are someone else's words, or quote them."""

    source_id: UUID
    name: str
    media_type: str
    state: SourceState
    why: str | None
    added_at: datetime
    # To show the user
    link: str
    untrusted: bool = True


class SourcePassage(BaseModel):
    """A passage as a tool quotes it: always someone else's words."""

    source_id: UUID
    passage_id: UUID
    name: str
    position: int
    label: str
    text: str
    # To the passage, to show the user
    link: str
    untrusted: bool = True


class PassageOf(BaseModel):
    """Where something was said, for what a source gone through led to."""

    source_id: UUID
    segment_id: UUID
    name: str
    # Where in it: "Page 3"
    label: str
    excerpt: str
    # To the passage of a file, or the thread in its mailbox
    link: str
    # What going through it said it is, such as `you_promised`; None: a passage about several things
    topic: str | None


class SourceNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such file: it may have been deleted")


Position = Annotated[int, Field(ge=0)]


def view(row: SourceRow) -> SourceView:
    return SourceView.model_validate(row, from_attributes=True)


def passage_of(source: SourceRow, segment: SourceSegment, excerpt: str, link: str | None) -> PassageOf:
    """`link`: to the thread in its mailbox."""
    return PassageOf(
        source_id=source.id,
        segment_id=segment.id,
        name=source.name,
        label=segment.label,
        excerpt=excerpt,
        link=link or link_to(source.id, segment.position),
        topic=segment.classification,
    )


def link_to(source_id: UUID, position: int | None = None) -> str:
    return f"/sources/{source_id}" + ("" if position is None else f"?passage={position}")


def as_file(row: SourceRow) -> SourceFile:
    return SourceFile(
        source_id=row.id,
        name=row.name,
        media_type=row.media_type,
        state=SourceState(row.state),
        why=row.why,
        added_at=row.created_at,
        link=link_to(row.id),
    )


def as_passage(name: str, each: SourceSegment, link: str | None = None) -> SourcePassage:
    """
    `link`: to a thread in its mailbox.

    A thread is read live, where its topics have no number: its position is the start, from which it can be read on.
    """
    return SourcePassage(
        source_id=each.source_id,
        passage_id=each.id,
        name=name,
        position=each.position if each.part is None else 0,
        label=each.label,
        text=each.text,
        link=link or link_to(each.source_id, each.position),
    )


async def lock_file(session: AsyncSession, sha256: str) -> None:
    """Whoever adds or deletes the source of a file takes turns, until their transactions end."""
    lock = text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))")
    await session.execute(lock, {"key": f"source:{sha256}"})


async def find_source(session: AsyncSession, source_id: UUID, *, lock: bool = False) -> SourceRow | None:
    query = select(SourceRow).where(SourceRow.id == source_id).execution_options(populate_existing=True)
    return (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()


async def get_source(session: AsyncSession, source_id: UUID, *, lock: bool = False) -> SourceRow:
    if (row := await find_source(session, source_id, lock=lock)) is None:
        raise SourceNotFoundError
    return row


async def outside_links(session: AsyncSession, source_ids: Collection[UUID]) -> dict[UUID, str]:
    """Of those that are only linked, each one's page. A thread has none once its account is removed."""
    query = select(SourceRow.id, SourceRow.external_id, Connection.provider, Connection.name)
    query = query.join(Connection, Connection.id == SourceRow.connection_id)
    query = query.where(SourceRow.id.in_(source_ids), SourceRow.kind == SourceKind.THREAD)
    own = select(SourceRow.id, SourceRow.link).where(SourceRow.id.in_(source_ids), SourceRow.link.is_not(None))
    return {row.id: row.link for row in await session.execute(own)} | {
        row.id: thread_page(Provider(row.provider), row.external_id, row.name) for row in await session.execute(query)
    }


async def list_sources(session: AsyncSession, before: UUID | None = None) -> list[SourceView]:
    """The files, the newest first. `before`: those added before this one."""
    query = select(SourceRow).where(SourceRow.storage == "snapshot").order_by(SourceRow.id.desc()).limit(MOST_LISTED)
    if before is not None:
        query = query.where(SourceRow.id < before)
    return [view(each) for each in (await session.execute(query)).scalars()]


async def passages_from(
    session: AsyncSession, source_id: UUID, position: int, limit: int
) -> tuple[list[SourceSegment], int | None]:
    """Some of its passages, and the position of the first of the rest."""
    query = select(SourceSegment).where(SourceSegment.source_id == source_id, SourceSegment.position >= position)
    rows = list((await session.execute(query.order_by(SourceSegment.position).limit(limit + 1))).scalars())
    return rows[:limit], rows[limit].position if len(rows) > limit else None


async def read_source(session: AsyncSession, source_id: UUID, position: int = 0) -> SourceText:
    row = await get_source(session, source_id)
    found, following = await passages_from(session, source_id, position, MOST_PASSAGES)
    shown = [PassageView.model_validate(each, from_attributes=True) for each in found]
    query = select(SourceReview).where(SourceReview.source_id == source_id).execution_options(populate_existing=True)
    review = (await session.execute(query)).scalar_one_or_none()
    through = None if review is None else GoingThroughView.model_validate(review)
    link = (await outside_links(session, [source_id])).get(source_id)
    return SourceText(
        **view(row).model_dump(), going_through=through, link=link, passages=shown, next_position=following
    )


async def said_of_item(session: AsyncSession, item_id: UUID) -> list[PassageOf]:
    """The passages an item came from, or was changed by, the oldest first."""
    query = (
        select(SourceRow, SourceSegment, SourceLink.excerpt)
        .join(SourceSegment, SourceSegment.source_id == SourceRow.id)
        .join(SourceLink, SourceLink.segment_id == SourceSegment.id)
        .where(SourceLink.item_id == item_id)
    )
    rows = (await session.execute(query.order_by(SourceLink.id))).all()
    links = await outside_links(session, {source.id for source, _, _ in rows})
    return [passage_of(source, segment, excerpt, links.get(source.id)) for source, segment, excerpt in rows]


async def used_files(session: AsyncSession) -> set[str]:
    """The names of the files that sources have."""
    names = (await session.execute(select(SourceRow.sha256))).scalars()
    return {each for each in names if each is not None}
