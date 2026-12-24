"""
Going back to an earlier time (tech §2.8, level 2): what can be asked for, and what each one did.

Jess never does it: `secrets` checks the passkey, and the host updater carries it out and reports the result, which waits
on the server until Jess, in whichever database it then runs on, has it. Each is recorded once, by its id.
"""

from base64 import urlsafe_b64encode
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, StringConstraints
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.layer import Actor, CommandError, record_entry, record_failure
from jess.commands.settings import read_settings
from jess.db.access_tables import Passkey
from jess.db.go_back_models import GoBack
from jess.db.user import require_user
from shared.approval_contract import Action, AskApproval, Change


class NoSuchMomentError(CommandError):
    status = 422
    code = "no_such_moment"

    def __init__(self) -> None:
        super().__init__("I have no backup that goes back to then")


class NothingToUndoError(CommandError):
    code = "nothing_to_undo"

    def __init__(self) -> None:
        super().__init__("What you left is no longer on this server, so this can't be undone")


class ReportedGoBack(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    action: Action
    outcome: Literal["done", "failed"]
    at: AwareDatetime | None = None
    undo_until: AwareDatetime | None = None
    reason: Annotated[str, StringConstraints(max_length=2000)] | None = None
    happened_at: AwareDatetime


class GoBackView(BaseModel):
    """The newest one: whether it worked, and whether it can be undone."""

    id: UUID
    action: Action
    outcome: Literal["done", "failed"]
    at: AwareDatetime | None
    reason: str | None


class UndoView(BaseModel):
    id: UUID
    at: AwareDatetime
    until: AwareDatetime


class GoingBackView(BaseModel):
    # The oldest moment there is a backup of, here or in your bucket; None: none yet
    earliest: AwareDatetime | None
    last: GoBackView | None
    # The one that can be undone, while the database it left stays on this server
    undo: UndoView | None


async def read_going_back(session: AsyncSession, earliest: datetime | None) -> GoingBackView:
    last = (await session.scalars(select(GoBack).order_by(GoBack.happened_at.desc()).limit(1))).first()
    return GoingBackView(
        earliest=earliest,
        last=GoBackView.model_validate(last, from_attributes=True) if last else None,
        undo=await _undoable(session),
    )


async def _undoable(session: AsyncSession) -> UndoView | None:
    statement = select(GoBack).where(GoBack.undo_until.is_not(None)).order_by(GoBack.happened_at.desc()).limit(1)
    row = (await session.scalars(statement)).first()
    if row is None or row.at is None or row.undo_until is None or row.undo_until <= await database_now(session):
        return None
    return UndoView(id=row.id, at=row.at, until=row.undo_until)


async def approval_for(session: AsyncSession, change: Change, earliest: datetime | None) -> AskApproval:
    """What `secrets` is asked to confirm, once this change can be made: raises when it can't."""
    if change.at is not None and (earliest is None or not earliest <= change.at <= await database_now(session)):
        raise NoSuchMomentError
    if change.undoes is not None:
        undo = await _undoable(session)
        if undo is None or undo.id != change.undoes:
            raise NothingToUndoError
    passkeys = (await session.scalars(select(Passkey.credential_id))).all()
    return AskApproval(
        user=await require_user(session), change=change, passkeys=[urlsafe_b64encode(each) for each in passkeys]
    )


async def record_going_back(session: AsyncSession, result: ReportedGoBack) -> bool:
    """Record the result, once: False when it was recorded already."""
    if (await session.execute(select(GoBack.id).where(GoBack.id == result.id))).first():
        return False
    line = await _line(session, result)
    if result.outcome == "done":
        change_set_id = await record_entry(session, actor=Actor.SYSTEM, summary=line)
    else:
        change_set_id = await record_failure(session, actor=Actor.SYSTEM, summary=line, failure=result.reason or line)
    values = result.model_dump() | {"user_id": await require_user(session), "change_set_id": change_set_id}
    await session.execute(insert(GoBack).values(values))
    return True


async def _line(session: AsyncSession, result: ReportedGoBack) -> str:
    if result.at is None:
        return "Undid going back" if result.outcome == "done" else "Going back wasn't undone: nothing changed"
    settings = await read_settings(session)
    zone = ZoneInfo(settings.time_zone or settings.home_time_zone or "UTC")
    moment = f"{result.at.astimezone(zone):%a %d/%m %H:%M}"
    return f"Went back to {moment}" if result.outcome == "done" else f"Didn't go back to {moment}: nothing changed"
