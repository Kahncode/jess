"""The questions that can't wait for the next check-in (features §9b): today's in the brief, tomorrow's in the wrap."""

from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.briefing.mail import mail_is_connected
from jess.commands.calendars.days import starts, zone_or_utc
from jess.commands.decisions.kinds import KINDS
from jess.commands.decisions.templates import PAYLOAD
from jess.commands.decisions.views import DecisionState
from jess.commands.planning.settled import IN_THE_WAY, TASK
from jess.commands.rituals.kinds import NoSettings, PartKind, PartRow, RowLink, register_part
from jess.db.models import Decision
from jess.db.notification_models import NotificationKind


async def _questions(session: AsyncSession, now: datetime, wanted: ColumnElement[bool]) -> list[PartRow]:
    asking = [name for name, kind in KINDS.items() if kind.notifies is NotificationKind.DECISION]
    if not await mail_is_connected(session):
        asking = [each for each in asking if not each.startswith("mail.")]
    query = (
        select(Decision.id, Decision.payload, Decision.decide_by)
        .where(Decision.state == DecisionState.OPEN, func.coalesce(Decision.expires_at > now, True))
        .where(Decision.kind.in_(asking), wanted)
        .order_by(Decision.decide_by.asc().nulls_last(), Decision.id)
    )
    return [
        # What it is about may be someone else's: an event's title, whom an email goes to
        PartRow(
            text=PAYLOAD.validate_python(payload).title,
            untrusted=True,
            note="By" if decide_by else None,
            at=decide_by,
            link=RowLink(to="decision", id=str(decision_id)),
        )
        for decision_id, payload, decide_by in await session.execute(query)
    ]


async def _before(session: AsyncSession, now: datetime, days: int) -> ColumnElement[bool]:
    """Needed by the end of today, or of a day after."""
    zone = await zone_or_utc(session)
    return Decision.decide_by < starts(now.astimezone(zone).date() + timedelta(days=days), zone)


async def to_decide(session: AsyncSession, _: NoSettings, now: datetime) -> list[PartRow]:
    return await _questions(session, now, await _before(session, now, 1))


async def evening_questions(session: AsyncSession, _: NoSettings, now: datetime) -> list[PartRow]:
    """Those needed by tomorrow, and what came of the tasks that slipped today."""
    day = starts(now.astimezone(zone := await zone_or_utc(session)).date(), zone)
    matters = [Decision.matter_key.startswith(each, autoescape=True) for each in (IN_THE_WAY, TASK)]
    slipped = or_(*matters) & (Decision.created_at >= day)
    return await _questions(session, now, or_(await _before(session, now, 2), slipped))


DECIDE = register_part(
    PartKind(
        "brief.decide",
        "To decide today",
        NoSettings,
        to_decide,
        about="The questions that can't wait until the evening",
        counted=("question", "questions"),
        apart=True,
        only_new=True,
    )
)
QUESTIONS = register_part(
    PartKind(
        "wrap.questions",
        "Questions",
        NoSettings,
        evening_questions,
        about="What to decide by tomorrow, and what slipped and needs your word",
        counted=("question", "questions"),
        apart=True,
        only_new=True,
    )
)
