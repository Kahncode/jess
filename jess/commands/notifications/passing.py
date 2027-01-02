"""
One pass over what is held (tech §3.12): each candidate through the gate, and what goes out now as one notification.

It runs as the job `notifications.look` whenever a candidate comes or what decides changed, and at the time the next one
is looked at again. Passes take turns, so nothing goes out twice.

A pass locks the cards before their notifications, as your answer to a card does: neither waits for the other in a
circle, and an answer on its way is waited for.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.notifications.gate import Candidate, Moment, Verdict, counts, judge
from jess.commands.notifications.moments import read_moment
from jess.commands.notifications.out import send_out
from jess.commands.notifications.settling import settle_together
from jess.commands.notifications.words import why
from jess.commands.series import clock
from jess.commands.time_off.about import NOTHING, About, about_cards, spaces_of
from jess.commands.zones import zone_or_utc
from jess.db.models import Decision
from jess.db.notification_models import NotificationKind, NotificationReason, NotificationRow, NotificationState
from jess.db.user import require_user
from jess.jobs import defer_at, job

# What is due that close to another goes out with it
TOGETHER = timedelta(minutes=5)
JOB = "notifications.look"
# A job about to start may have read before this transaction commits: only one further ahead stands for another
_SURE = timedelta(minutes=1)
_QUEUED = text(
    "SELECT 1 FROM procrastinate_jobs WHERE task_name = :job AND status = 'todo'"
    " AND scheduled_at > :sure AND scheduled_at <= :at LIMIT 1"
)


@job(name=JOB)
async def look(session: AsyncSession) -> None:
    await pass_over(session, clock.now())


async def look_at(session: AsyncSession, at: datetime) -> None:
    """Queue a pass for then, unless one before it is sure to queue the next."""
    known = {"job": JOB, "sure": clock.now() + _SURE, "at": at}
    if (await session.execute(_QUEUED, known)).first() is None:
        await defer_at(session, at, look)


async def look_again(session: AsyncSession) -> None:
    """What decides changed, such as your windows: what is held may go out sooner, or never."""
    held = select(NotificationRow.id).where(NotificationRow.state == NotificationState.HELD).limit(1)
    if (await session.execute(held)).first() is not None:
        await defer_at(session, clock.now(), look)


async def pass_over(session: AsyncSession, now: datetime) -> None:
    turn = text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))")
    await session.execute(turn, {"key": f"notifications:{await require_user(session)}"})
    await settle_together(session)
    rows = await _lock_due(session, now + TOGETHER)
    if any(row.look_at is not None and row.look_at <= now for row in rows):
        await _go_through(session, rows, now)
    await session.flush()
    earliest = select(func.min(NotificationRow.look_at)).where(NotificationRow.state == NotificationState.HELD)
    if (following := (await session.execute(earliest)).scalar_one()) is not None:
        await look_at(session, max(following, now))


async def _lock_due(session: AsyncSession, by: datetime) -> Sequence[NotificationRow]:
    due = (NotificationRow.state == NotificationState.HELD, NotificationRow.look_at <= by)
    of_due = select(NotificationRow.decision_id).where(*due)
    cards = select(Decision.id).where(Decision.id.in_(of_due)).order_by(Decision.id)
    locked = (await session.execute(cards.with_for_update(read=True, key_share=True))).scalars().all()
    # One that came since, whose card isn't locked, is for the next pass
    ours = NotificationRow.decision_id.is_(None) | NotificationRow.decision_id.in_(locked)
    query = select(NotificationRow).where(*due, ours).order_by(NotificationRow.created_at, NotificationRow.id)
    held = query.with_for_update().execution_options(populate_existing=True)
    return (await session.execute(held)).scalars().all()


async def _go_through(session: AsyncSession, rows: Sequence[NotificationRow], now: datetime) -> None:
    moment, zone = await read_moment(session, now), await zone_or_utc(session)
    about = await _about(session, rows)
    out: list[NotificationRow] = []
    for row in rows:
        kind = NotificationKind(row.kind)
        verdict = judge(Candidate(kind, row.sort, row.decide_by, row.since, about.get(row.id, NOTHING)), moment)
        await _keep(session, row, verdict, why(verdict, kind, row.decide_by, moment, zone))
        if verdict.state is NotificationState.SENT:
            out.append(row)
    if not out:
        return
    if await send_out(session, out, now, zone, last=_is_last(out, moment)) is None:
        verdict = Verdict(NotificationState.REFUSED, NotificationReason.NO_DEVICE)
        for row in out:
            await _keep(session, row, verdict, why(verdict, NotificationKind(row.kind), row.decide_by, moment, zone))


async def _about(session: AsyncSession, rows: Sequence[NotificationRow]) -> dict[UUID, About]:
    """The spaces each is about: its card's, or those of the task you do together."""
    cards = await about_cards(session, {row.decision_id for row in rows if row.decision_id is not None})
    tasks = {row.id: UUID(row.matter.partition(":")[2]) for row in rows if row.kind == NotificationKind.TOGETHER}
    spaces = await spaces_of(session, set(tasks.values()))
    found = {row.id: cards[row.decision_id] for row in rows if row.decision_id is not None and row.decision_id in cards}
    return found | {each: frozenset({spaces[item_id]}) for each, item_id in tasks.items() if item_id in spaces}


def _is_last(rows: Sequence[NotificationRow], moment: Moment) -> bool:
    return moment.left == 1 and any(counts(NotificationKind(row.kind)) for row in rows)


async def _keep(session: AsyncSession, row: NotificationRow, verdict: Verdict, said: str) -> None:
    """What the gate said. One let through is marked sent once it went (`out`)."""
    values = {"reason": verdict.reason.value, "why": said}
    if verdict.state is not NotificationState.SENT:
        values |= {"state": verdict.state.value, "look_at": verdict.look_at}
    await session.execute(update(NotificationRow).where(NotificationRow.id == row.id).values(**values))
