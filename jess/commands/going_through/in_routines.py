"""
Going through your new mail and documents, as parts of a routine (features §10, §5b): each finds the tasks in them.

What each finds comes as one card for its conversation or its document, as when you ask for one. The part says which it
started on: what came since the routine last ran, or what started it. An email gone through already isn't again,
and a document is once: the part then only says which came.
"""

from collections.abc import Sequence
from datetime import timedelta
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import any_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.emails import ThreadRef
from jess.commands.going_through.starting import go_through, go_through_thread
from jess.commands.routines.events import FILE, MAIL, email_row, file_row, ids_of
from jess.commands.routines.kinds import Moment, PartKind, PartRow, no_rows, register_part
from jess.commands.sources.views import SourceKind, SourceState
from jess.db.connection_models import Connection
from jess.db.mail_models import EmailRow
from jess.db.source_models import KeptFile, SourceReview, SourceRow

# The first time, or after a long while
_AT_MOST = timedelta(days=7)
_FIRST = timedelta(days=1)
# A read of a mailbox that was under way as the routine last ran: its emails were kept then, and seen only now
_UNDER_WAY = timedelta(minutes=10)


class GoThroughSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    # The newest first
    most: Annotated[int, Field(ge=1, le=50, title="How many at most")] = 20


def _new_mail(moment: Moment):  # noqa: ANN202 - a condition of a query
    """By when Jess read it: an email may be dated before the routine last ran, and be read after."""
    if moment.since is None:
        return EmailRow.at > moment.now - _FIRST
    return (EmailRow.created_at > moment.since - _UNDER_WAY) & (EmailRow.at > moment.now - _AT_MOST)


async def _mail(session: AsyncSession, settings: GoThroughSettings, moment: Moment) -> Sequence[PartRow]:
    email = EmailRow
    query = (
        select(email)
        .join(Connection, Connection.id == email.connection_id)
        .where(Connection.mail, ~email.sent)
        .order_by(email.at.desc(), email.id.desc())
    )
    if named := ids_of(moment.events, MAIL):
        query = query.where(email.id.in_(named))
    else:
        read = (
            select(SourceReview.source_id)
            .join(SourceRow, SourceRow.id == SourceReview.source_id)
            .where(SourceRow.connection_id == email.connection_id, SourceRow.external_id == email.thread_id)
            .where(email.external_id == any_(SourceReview.emails))
        )
        query = query.where(~email.automatic, _new_mail(moment), ~read.exists())
    # Of each conversation, its last
    latest: dict[ThreadRef, EmailRow] = {}
    for each in (await session.execute(query)).scalars():
        latest.setdefault(ThreadRef(connection_id=each.connection_id, thread_id=each.thread_id), each)
    chosen = list(latest.items())[: settings.most]
    for thread, _ in chosen:
        await go_through_thread(session, thread)
    return [email_row(each) for _, each in chosen]


async def _documents(session: AsyncSession, settings: GoThroughSettings, moment: Moment) -> Sequence[PartRow]:
    made = select(KeptFile.id).where(KeptFile.source_id == SourceRow.id).exists()
    # A file is gone through by itself as soon as it is read, so its review says when that was
    read_at = func.coalesce(SourceReview.created_at, SourceRow.created_at)
    query = (
        select(SourceRow)
        .outerjoin(SourceReview, SourceReview.source_id == SourceRow.id)
        .where(SourceRow.kind != SourceKind.MEETING, SourceRow.storage == "snapshot")
        .where(SourceRow.state == SourceState.READY, ~made)
    )
    if named := ids_of(moment.events, FILE):
        query = query.where(SourceRow.id.in_(named))
    else:
        query = query.where(read_at > max(moment.since or moment.now - _FIRST, moment.now - _AT_MOST))
    query = query.order_by(read_at.desc(), SourceRow.id.desc()).limit(settings.most)
    chosen = list((await session.execute(query)).scalars())
    for each in chosen:
        await go_through(session, each.id)
    return [file_row(each) for each in chosen]


MAIL_PART = register_part(
    PartKind(
        "mail.go_through",
        "Go through your new mail",
        GoThroughSettings,
        no_rows,
        of_run=_mail,
        about="The conversations with new emails, each with the tasks I find on one card",
        counted=("conversation gone through", "conversations gone through"),
    )
)
DOCUMENTS_PART = register_part(
    PartKind(
        "documents.go_through",
        "Go through your new documents",
        GoThroughSettings,
        no_rows,
        of_run=_documents,
        about="The files you added, each with the tasks I find on one card",
    )
)
