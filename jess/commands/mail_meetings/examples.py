"""A question about a meeting, for the examples of the commands about it (`Command.example`)."""

import uuid
from datetime import UTC, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, execute
from jess.commands.mail.choosing import ChooseMail
from jess.commands.mail_meetings.asking import question
from jess.db.mail_meeting_models import MailMeeting
from jess.db.user import require_user

_AT = datetime(2099, 1, 5, 9, tzinfo=UTC)


async def example_question(session: AsyncSession) -> UUID:
    account = await ChooseMail.example(session)
    await execute(session, account, actor=Actor.YOU)
    of = {"connection_id": account.connection_id, "thread_id": uuid.uuid4().hex, "state": "asking", "seen_at": _AT}
    new = insert(MailMeeting).values(
        id=uuid.uuid7(), user_id=await require_user(session), title="Budget", day=_AT.date(), unclear=["time"], **of
    )
    meeting = (await session.execute(new.returning(MailMeeting))).scalar_one()
    raised = await execute(session, question(meeting, "time", _AT, ZoneInfo("UTC")), actor=Actor.JESS)
    assert raised.value is not None  # noqa: S101 - it is new
    return raised.value.id
