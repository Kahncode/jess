"""
The tasks found in an email (D134): proposed on the one card of its thread, as whatever comes from outside is.

A thread is a capture of the source `mail`, sorted from the start: its review, your yes to all or some, your changes
and the count of your answers are the captures'. Its text is never kept.
"""

import uuid
from typing import Self
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.asking import things_of
from jess.commands.captures.reading import Reading
from jess.commands.captures.sorting import lock_sorting, propose
from jess.commands.captures.views import CaptureState, Outcome, Source, get_capture
from jess.commands.layer import Command, Done
from jess.commands.mail_sorting.learning import SortedEmailNotFoundError
from jess.commands.wording import key_of
from jess.db.capture_models import Capture, CaptureThing
from jess.db.connection_models import Connection
from jess.db.mail_models import EmailRow
from jess.db.mail_sorting_models import SortedEmail
from jess.db.source_models import SourceReview, SourceRow
from jess.db.user import require_user


class ProposeFromMail(Command[None]):
    """What an email asks you to do, for you to accept or leave out. What its thread had already isn't asked again."""

    command = "mail.propose"
    email_id: UUID
    readings: tuple[Reading, ...]
    # For each, whether an answer to the email is all there is to do. Empty: none is
    answers: tuple[bool, ...] = ()

    async def apply(self, session: AsyncSession) -> Done[None]:
        await lock_sorting(session)
        query = select(EmailRow, Connection.space_id).join(Connection, Connection.id == EmailRow.connection_id)
        found = (await session.execute(query.where(EmailRow.id == self.email_id))).one_or_none()
        if found is None:
            raise SortedEmailNotFoundError
        email, space_id = found
        capture = await _capture_of(session, email, space_id)
        there = await things_of(session, capture.id)
        seen = {key_of(Reading.model_validate(each.reading).title) for each in there}
        new = list({key: each for each in self.readings if (key := key_of(each.title)) not in seen}.values())
        after = max((each.position for each in there), default=-1) + 1
        outcomes = await propose(session, capture, new, after)
        alone = {each.title for each, answers in zip(self.readings, self.answers, strict=False) if answers}
        if at := [position for position, each in enumerate(new, start=after) if each.title in alone]:
            answering = CaptureThing.capture_id == capture.id, CaptureThing.position.in_(at)
            await session.execute(update(CaptureThing).where(*answering).values(answers=True))
        await session.execute(update(SortedEmail).where(SortedEmail.email_id == email.id).values(capture_id=capture.id))
        added = outcomes.count(Outcome.ADDED)
        said = f"added {added}, asked about {len(outcomes) - added}" if added else f"asked about {len(outcomes)}"
        return Done(f"Tasks in an email: {said}", None, space_id=space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.mail_sorting.examples import example_proposing  # noqa: PLC0415 - as in `learning`

        email_id, readings = await example_proposing(session)
        return cls(email_id=email_id, readings=readings)


async def capture_of_thread(session: AsyncSession, connection_id: UUID, thread_id: str) -> UUID | None:
    """The one card of a thread, whether its emails were sorted or it was gone through first. None: it has none yet."""
    of_emails = (
        select(SortedEmail.capture_id)
        .join(EmailRow, EmailRow.id == SortedEmail.email_id)
        .where(EmailRow.connection_id == connection_id, EmailRow.thread_id == thread_id)
        .where(SortedEmail.capture_id.is_not(None))
    )
    of_source = (
        select(SourceReview.capture_id)
        .join(SourceRow, SourceRow.id == SourceReview.source_id)
        .where(SourceRow.connection_id == connection_id, SourceRow.external_id == thread_id)
        .where(SourceReview.capture_id.is_not(None))
    )
    return (await session.execute(of_emails.union(of_source).limit(1))).scalar_one_or_none()


async def _capture_of(session: AsyncSession, email: EmailRow, space_id: UUID) -> Capture:
    """The thread's, made with its first task."""
    capture_id = await capture_of_thread(session, email.connection_id, email.thread_id)
    if capture_id is None:
        capture_id = uuid.uuid7()
        values = {"source": Source.MAIL, "outside": True, "state": CaptureState.SORTED, "space_id": space_id}
        new = insert(Capture).values(id=capture_id, user_id=await require_user(session), **values)
        await session.execute(new)
    return await get_capture(session, capture_id, lock=True)
