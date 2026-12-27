"""An event for the meeting arrived, as when someone else sent the invitation: its card or its question closes."""

from typing import Self
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.decisions.effects import close
from jess.commands.decisions.views import DecisionState
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.mail_meetings.matching import event_for, event_on
from jess.commands.mail_meetings.settling import clocks_of
from jess.db.mail_meeting_models import MailMeeting
from jess.db.models import Decision


class CloseMeetingCard(Command[bool]):
    """It is no answer of yours. Its value: whether it was open."""

    command = "mail.close_meeting"
    decision_id: UUID
    why: str

    async def apply(self, session: AsyncSession) -> Done[bool]:
        query = select(Decision).where(Decision.id == self.decision_id, Decision.state == DecisionState.OPEN)
        if (row := (await session.execute(query.with_for_update())).scalar_one_or_none()) is None:
            return Done(self.why, value=False)
        await close(session, row, DecisionState.DISMISSED, None)
        return Done(self.why, value=True)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.mail_meetings.examples import example_question  # noqa: PLC0415 - examples use the commands

        return cls(decision_id=await example_question(session), why="The meeting is in your calendar")


async def close_arrived(session: AsyncSession) -> None:
    """After a sync. What you said yes to has no open card left."""
    query = (
        select(MailMeeting)
        .join(Decision, Decision.id == MailMeeting.decision_id)
        .where(Decision.state == DecisionState.OPEN)
    )
    zone = await zone_or_utc(session)
    for meeting in (await session.execute(query)).scalars().all():
        found = None
        if meeting.starts_at is not None and meeting.ends_at is not None:
            found = await event_for(session, meeting.people, starts_at=meeting.starts_at, ends_at=meeting.ends_at)
        elif meeting.day is not None:
            found = await event_on(session, meeting.people, meeting.day, clocks_of(meeting, zone))
        if found is not None and meeting.decision_id is not None:
            said = CloseMeetingCard(decision_id=meeting.decision_id, why="The meeting is in your calendar already")
            await execute(session, said, actor=Actor.JESS)
            await session.execute(update(MailMeeting).where(MailMeeting.id == meeting.id).values(state="there"))
