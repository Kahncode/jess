"""The test calls of a connection's writes (tech §5.6): one event written to the Jess calendar and removed, for real."""

import uuid
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.jess_calendar import jess_calendar
from jess.commands.calendars.writes import CalendarWriteFailedError, EventWrite, LeftEvent, Reason, new_event_id
from jess.commands.calendars.writing import carry_out
from jess.commands.connections.reading import ProblemView, signed_in
from jess.commands.connections.views import read_row
from jess.commands.secrets.client import SecretsClient
from jess.providers.problems import PermissionMissingError, ProviderError
from jess.providers.writing import EventContent
from shared.sign_in_contract import Permission

_LASTS = timedelta(minutes=5)


class CheckState(StrEnum):
    WORKS = "works"
    FAILED = "failed"
    # The Jess calendar isn't in this account, or not set up yet
    NOT_HERE = "not_here"


class WriteCheck(BaseModel):
    state: CheckState
    # `failed`: why, with the account's problem when it is one
    reason: Reason | None = None
    problem: ProblemView | None = None
    # `failed`: the test's own event, when it couldn't be removed
    left: list[LeftEvent] = []


class WritesTest(BaseModel):
    jess_calendar: WriteCheck
    # Travel time on the account's main calendar: whether you allowed it. Nothing is written there
    travel: WriteCheck


class _OnlyATestError(Exception):
    """Ends the test's set, so its event is taken back as any failed set's is."""


async def try_writes(session: AsyncSession, client: SecretsClient, connection_id: UUID, now: datetime) -> WritesTest:
    row = await read_row(session, connection_id)
    try:
        account = await signed_in(session, client, row)
    except ProviderError as error:
        failed = _failed(error)
        return WritesTest(jess_calendar=failed, travel=failed)
    travel = WriteCheck(state=CheckState.WORKS)
    if Permission.OWN_EVENTS_WRITE not in account.granted:
        travel = _failed(PermissionMissingError(Permission.OWN_EVENTS_WRITE))
    calendar = await jess_calendar(session)
    if calendar is None or calendar.account_id != account.account_id:
        return WritesTest(jess_calendar=WriteCheck(state=CheckState.NOT_HERE), travel=travel)
    starts_at = now.replace(microsecond=0)
    content = EventContent(
        item_id=uuid.uuid7(), title="Test", starts_at=starts_at, ends_at=starts_at + _LASTS, busy=False
    )

    async def finish() -> tuple[UUID, None]:
        raise _OnlyATestError

    try:
        await carry_out(session, client, [EventWrite(calendar, new_event_id(), content)], finish, now)
    except _OnlyATestError:
        return WritesTest(jess_calendar=WriteCheck(state=CheckState.WORKS), travel=travel)
    except CalendarWriteFailedError as error:
        check = WriteCheck(state=CheckState.FAILED, reason=error.reason, problem=error.problem, left=list(error.left))
        return WritesTest(jess_calendar=check, travel=travel)
    raise AssertionError


def _failed(error: ProviderError) -> WriteCheck:
    return WriteCheck(state=CheckState.FAILED, reason=Reason.ACCOUNT, problem=ProblemView.of(error))
