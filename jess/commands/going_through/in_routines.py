"""
Going through your new mail and documents, as parts of a routine (features §10, §5b): each finds the tasks in them.

What each finds comes as one card for its conversation or its document, as when you ask for one. The part says which it
started on: what came since the routine last ran, or what started it. One gone through already isn't again.
"""

from collections.abc import Sequence
from datetime import timedelta
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import any_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.emails import ThreadRef
from jess.commands.going_through.starting import go_through, go_through_thread
from jess.commands.routines.events import FILE, MAIL, email_row, file_row, ids_of
from jess.commands.routines.kinds import Moment, PartKind, PartRow, no_rows, register_part
from jess.commands.sources.views import SourceState
from jess.db.connection_models import Connection
from jess.db.mail_models import EmailRow
from jess.db.source_models import KeptFile, SourceReview, SourceRow

# The first time, or after a long while
_AT_MOST = timedelta(days=7)
_FIRST = timedelta(days=1)


class GoThroughSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    # The newest first
    most: Annotated[int, Field(ge=1, le=50)] = 20


def _after(moment: Moment):  # noqa: ANN202 - a time
    return max(moment.since or moment.now - _FIRST, moment.now - _AT_MOST)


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
        query = query.where(~email.automatic, email.at > _after(moment), ~read.exists())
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
    done = select(SourceReview.source_id).where(SourceReview.source_id == SourceRow.id).exists()
    query = select(SourceRow).where(SourceRow.storage == "snapshot", SourceRow.state == SourceState.READY, ~made, ~done)
    if named := ids_of(moment.events, FILE):
        query = query.where(SourceRow.id.in_(named))
    else:
        query = query.where(SourceRow.created_at > _after(moment))
    query = query.order_by(SourceRow.created_at.desc(), SourceRow.id.desc()).limit(settings.most)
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
