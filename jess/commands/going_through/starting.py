"""
Starting to go through a source (features §5b): once for a document, and again for a thread that grew.

Whatever starts it, one run at a time does, and a failure is tried again with the backoff of runs, then every hour.
"""

import uuid
from datetime import timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.thread import ThreadRead
from jess.commands.decisions.views import database_now
from jess.commands.effects.emails import ThreadRef
from jess.commands.layer import CommandError, NotFoundError
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.policy import BACKOFF
from jess.commands.sources.queueing import Failure
from jess.commands.sources.views import SourceKind, SourceState, get_source
from jess.db.connection_models import Connection
from jess.db.mail_models import EmailRow
from jess.db.source_models import SourceReview, SourceRow
from jess.db.time_models import Run
from jess.db.user import require_user
from jess.jobs import defer, defer_at, job

LOOK_AGAIN = timedelta(minutes=10)
_FORGOTTEN = {"failure": None, "why": None, "next_try_at": None, "tries": 0}
_THREAD_TYPE = "message/rfc822"


class NotReadyError(CommandError):
    code = "not_ready"

    def __init__(self) -> None:
        super().__init__("I haven't read this file, so I can't go through it")


class ThreadNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such conversation: its account may have been removed")


async def find_thread(session: AsyncSession, thread: ThreadRef) -> SourceRow | None:
    query = select(SourceRow).where(
        SourceRow.connection_id == thread.connection_id, SourceRow.external_id == thread.thread_id
    )
    return (await session.execute(query)).scalar_one_or_none()


async def find_review(session: AsyncSession, source_id: UUID, *, lock: bool = False) -> SourceReview | None:
    query = select(SourceReview).where(SourceReview.source_id == source_id).execution_options(populate_existing=True)
    return (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()


async def go_through(session: AsyncSession, source_id: UUID, *, labelled: bool = False) -> bool:
    """
    Queue it. False: it is kept here and was gone through already, or it is under way.

    A thread under way goes again once that ends, as its run may have read it before what is new came.
    `labelled`: for the label "Jess" alone, so it is left if you took that off meanwhile.
    """
    source = await get_source(session, source_id, lock=True)
    if source.state != SourceState.READY:
        raise NotReadyError
    review = await find_review(session, source_id, lock=True)
    if review is not None and review.state in {"waiting", "done"} and not _grows(source):
        return False
    if review is not None and review.state == "waiting":
        # Asked for by you, it goes whatever becomes of the label
        await _note(session, source_id, again_labelled=labelled and review.again_labelled is not False)
        return False
    await _queue(session, source_id, labelled=labelled)
    return True


async def _queue(session: AsyncSession, source_id: UUID, *, labelled: bool) -> None:
    values = {"state": "waiting", "labelled": labelled, "again_labelled": None, "run_id": None} | _FORGOTTEN
    new = insert(SourceReview).values(source_id=source_id, user_id=await require_user(session), **values)
    await session.execute(new.on_conflict_do_update(index_elements=[SourceReview.source_id], set_=values))
    await defer(session, start_going_through, source_id=str(source_id))


def _grows(source: SourceRow) -> bool:
    return source.storage == "reference"


async def go_through_thread(session: AsyncSession, thread: ThreadRef, *, labelled: bool = False) -> tuple[UUID, bool]:
    """Its source, made the first time: ids and a subject, never its text."""
    if (source := await find_thread(session, thread)) is None:
        account = select(Connection.space_id).where(Connection.id == thread.connection_id)
        if (space_id := (await session.execute(account)).scalar_one_or_none()) is None:
            raise ThreadNotFoundError
        first = select(EmailRow.subject, EmailRow.at).where(
            EmailRow.connection_id == thread.connection_id, EmailRow.thread_id == thread.thread_id
        )
        email = (await session.execute(first.order_by(EmailRow.at).limit(1))).one_or_none()
        values = {
            "id": uuid.uuid7(),
            "user_id": await require_user(session),
            "kind": SourceKind.THREAD,
            "storage": "reference",
            "connection_id": thread.connection_id,
            "external_id": thread.thread_id,
            "name": email.subject if email else "",
            "occurred_at": email.at if email else None,
            "media_type": _THREAD_TYPE,
            "size_bytes": 0,
            "space_id": space_id,
            "state": SourceState.READY,
        }
        await session.execute(insert(SourceRow).values(**values).on_conflict_do_nothing())
        source = await find_thread(session, thread)
        assert source is not None  # noqa: S101 - just made, by this transaction or another
    return source.id, await go_through(session, source.id, labelled=labelled)


async def follow_labels(session: AsyncSession, connection_id: UUID, labelled: set[str], grown: set[str]) -> None:
    """After a read of the mailbox: the threads you put "Jess" on, and those that had it and have a new email."""
    had = (
        select(SourceRow.external_id)
        .join(SourceReview, SourceReview.source_id == SourceRow.id)
        .where(SourceRow.connection_id == connection_id, SourceRow.external_id.in_(grown), SourceReview.labelled)
    )
    again = {each for each in (await session.execute(had)).scalars() if each is not None}
    for thread_id in sorted(labelled | again):
        await go_through_thread(session, ThreadRef(connection_id=connection_id, thread_id=thread_id), labelled=True)


@job(name="sources.go_through")
async def start_going_through(session: AsyncSession, source_id: str) -> None:
    """Queue its run. Does nothing for one that is gone, done, or not due yet."""
    from jess.commands.going_through.through_run import go_through_source  # noqa: PLC0415 - it uses this
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415 - it uses the commands

    review = await find_review(session, UUID(source_id), lock=True)
    now = await database_now(session)
    if review is None or review.state == "done":
        return
    if review.state == "failed" and (review.next_try_at is None or review.next_try_at > now):
        return
    status = (await session.execute(select(Run.status).where(Run.id == review.run_id))).scalar_one_or_none()
    if status == "running":
        await defer_at(session, now + LOOK_AGAIN, start_going_through, source_id=source_id)
        return
    if status == "stopped" and review.state == "waiting":
        await cant_go_through(session, review.source_id, STOPPED)
        return
    # The reader (tech §1.3): no tools, and someone else's words from the start
    run_id = await queue_run(session, go_through_source, NewRun(RunKind.MODEL, "background", tainted=True))
    await _note(session, review.source_id, run_id=run_id)
    await defer_at(session, now + LOOK_AGAIN, start_going_through, source_id=source_id)


STOPPED = Failure("stopped", "You stopped me before I was done", again=False)


async def cant_go_through(session: AsyncSession, source_id: UUID, failure: Failure) -> None:
    review = await find_review(session, source_id, lock=True)
    if review is None or review.state == "done":
        return
    if review.again_labelled is not None and not failure.again and failure is not STOPPED:
        await _queue(session, source_id, labelled=review.again_labelled)
        return
    next_try = None
    if failure.again:
        next_try = await database_now(session) + BACKOFF[min(review.tries, len(BACKOFF) - 1)]
        await defer_at(session, next_try, start_going_through, source_id=str(source_id))
    failed = {"state": "failed", "failure": failure.code, "why": failure.why, "tries": review.tries + 1}
    await _note(session, source_id, **failed, next_try_at=next_try, run_id=None)


async def gone_through(session: AsyncSession, review: SourceReview, emails: list[str], read: ThreadRead | None) -> None:
    """`review`: as it is now, locked. It goes again at once if it was asked for meanwhile."""
    again = review.again_labelled
    done: dict[str, object] = {"state": "done", "emails": emails, "run_id": None} | _FORGOTTEN
    if read is not None:
        done |= {"thread_emails": read.emails, "thread_first_at": read.first_at, "thread_last_at": read.last_at}
    await _note(session, review.source_id, **done)
    if again is not None:
        await _queue(session, review.source_id, labelled=again)


async def note_label(session: AsyncSession, source_id: UUID, *, labelled: bool) -> None:
    await _note(session, source_id, labelled=labelled)


async def name_thread(session: AsyncSession, source_id: UUID, subject: str) -> None:
    named = update(SourceRow).where(SourceRow.id == source_id).values(name=subject.replace("\0", ""))
    await session.execute(named)


async def _note(session: AsyncSession, source_id: UUID, **values: object) -> None:
    await session.execute(update(SourceReview).where(SourceReview.source_id == source_id).values(**values))
