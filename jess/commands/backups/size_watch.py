"""
The size watch (tech §2.8): near the limit you set for your bucket, one card proposes deleting old backups.

After each copy that worked: from nine tenths of the limit, it asks to keep the last month, or more with Change it.
A no is final until the next tenth of the limit; another limit or another bucket asks anew. Back under it, the card
closes. With nothing old enough to delete, it asks nothing.
"""

import calendar
from datetime import date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.cleanup import (
    GB,
    MATTER,
    DeleteOldBackups,
    action_of,
    ask,
    go_on,
    last_card,
    under_way,
)
from jess.commands.decisions.answering import DismissDecision, open_card
from jess.commands.decisions.views import DecisionState, DecisionView, database_now
from jess.commands.layer import Actor, CommandError, Executed, NotFoundError, execute
from jess.commands.runs.cards import home_zone
from jess.commands.secrets.client import SecretsClient
from jess.commands.settings import read_settings
from jess.db.models import Decision
from jess.db.user import require_user
from shared.secrets_contract import LOCK_DAYS, BucketView, Cleanup

# After a yes, a size that stays near the limit is asked about again this much later
_AFTER_A_YES = timedelta(days=30)


class NothingToDeleteError(CommandError):
    code = "nothing_to_delete"

    def __init__(self) -> None:
        super().__init__("No backup is older than that, so there would be nothing to delete")


class NotAboutBackupsError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("This card isn't about old backups")


def keeps_from(now: datetime, months: int, zone: ZoneInfo) -> datetime:
    """
    The start of the day, that many months ago: what is older goes.

    Never less than the bucket's lock, as after February, whose month is shorter.
    """
    today = now.astimezone(zone).date()
    year, month = divmod(today.year * 12 + today.month - 1 - months, 12)
    day = date(year, month + 1, min(today.day, calendar.monthrange(year, month + 1)[1]))
    return datetime.combine(min(day, today - timedelta(days=LOCK_DAYS)), time(), zone)


async def watch_size(session: AsyncSession, secrets: SecretsClient, bucket: BucketView) -> None:
    """Ask, ask again, or close the card, for the bucket as the last copy left it."""
    if (cleanup := await under_way(session)) is not None:
        await go_on(session, secrets, cleanup)
        return
    limit = (await read_settings(session)).backup_limit_gb
    card = await last_card(session)
    asked = await action_of(session, card.id) if card else None
    if bucket.size_bytes * 10 < limit * GB * 9:
        await _close(session, card)
        return
    if card and asked and not await _asks_again(session, card, asked, bucket, limit):
        return
    months = asked.months if card and asked and card.state == DecisionState.OPEN else 1
    action = await _proposal(session, secrets, bucket, limit, months)
    if action is None:
        await _close(session, card)
    else:
        await execute(session, await ask(session, action), actor=Actor.JESS)


async def _asks_again(
    session: AsyncSession, card: Decision, asked: DeleteOldBackups, bucket: BucketView, limit: int
) -> bool:
    if (asked.secret_id, asked.limit_gb) != (bucket.secret_id, limit) or bucket.size_bytes >= asked.ask_again_bytes:
        return True
    if card.state != DecisionState.ANSWERED or not (card.answer or {}).get("approved") or card.answered_at is None:
        return False
    return card.answered_at < await database_now(session) - _AFTER_A_YES


async def _close(session: AsyncSession, card: Decision | None) -> None:
    if card is not None and card.state == DecisionState.OPEN:
        await execute(session, DismissDecision(decision_id=card.id, version=card.version), actor=Actor.SYSTEM)


async def _proposal(
    session: AsyncSession, secrets: SecretsClient, bucket: BucketView, limit: int, months: int
) -> DeleteOldBackups | None:
    """The cleanup that keeps this many months; None when nothing is older."""
    before = keeps_from(await database_now(session), months, await home_zone(session))
    asked = Cleanup(user=await require_user(session), secret_id=bucket.secret_id, before=before)
    old = await secrets.old_backups(asked)
    if old.count == 0:
        return None
    return DeleteOldBackups(
        secret_id=bucket.secret_id,
        bucket=bucket.name,
        before=before,
        months=months,
        count=old.count,
        frees_bytes=old.size_bytes,
        size_bytes=bucket.size_bytes,
        weekly_bytes=old.weekly_bytes,
        limit_gb=limit,
    )


async def keep_months(
    session: AsyncSession, secrets: SecretsClient, decision_id: UUID, version: int, months: int
) -> Executed[DecisionView | None]:
    """Change it: the open card asks again, to keep this many months. Nothing is deleted, and it needs its own yes."""
    row, _ = await open_card(session, decision_id, version)
    if row.matter_key != MATTER:
        raise NotAboutBackupsError
    bucket = await secrets.bucket(await require_user(session))
    limit = (await read_settings(session)).backup_limit_gb
    if (action := await _proposal(session, secrets, bucket, limit, months)) is None:
        raise NothingToDeleteError
    return await execute(session, await ask(session, action), actor=Actor.YOU)
