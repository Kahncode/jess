"""
The Jess calendar (tech §5.1): one for each instance, found again whatever happened to it, or made.

It is looked for by the id Jess kept, then by the mark in its description. A calendar that is only called "Jess", or that
another instance marked, is yours to say: nothing is used, and none is made, before you do.
"""

from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.commands import KeepJessCalendar
from jess.commands.calendars.days import zone_or_utc
from jess.commands.calendars.writes import WritableCalendar
from jess.commands.connections.broker import calendars_through
from jess.commands.connections.commands import SaveCalendars
from jess.commands.connections.reading import ProblemView, events_refused, signed_in
from jess.commands.connections.views import read_row
from jess.commands.layer import Actor, execute
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import AddressNotAllowedError
from jess.db.calendar_write_models import JessCalendarRow
from jess.db.connection_models import CalendarRow, Connection
from jess.db.pause import refuse_while_read_only
from jess.db.user import require_user
from jess.providers.calendars import Calendar, Role
from jess.providers.problems import ProviderError
from jess.providers.writing import WriteRefusedError
from shared.calendar_contract import JESS_CALENDAR_NAME, UseCalendar
from shared.sign_in_contract import Provider, SignedInAccount

_LOCK = text("SELECT pg_advisory_xact_lock(hashtextextended('jess-calendar:' || jess_user_id(), 0))")


class WhyAsk(StrEnum):
    # It is only called so
    NAME = "name"
    # Another instance of Jess marked it: one you had before, or have elsewhere
    ANOTHER_JESS = "another_jess"


class Candidate(BaseModel):
    """A calendar that may be Jess's: only you know."""

    calendar_id: str
    name: str
    why: WhyAsk


class YourAnswer(BaseModel):
    """What you said of the candidates: use this one, or make a new one."""

    model_config = ConfigDict(extra="forbid")

    use: str | None = None
    make_new: bool = False


class JessCalendarSetup(BaseModel):
    """
    What came of it.

    `ready`: it was found, or you said which it is. `made`: a new one. `ask`: is one of these yours? `elsewhere`: another
    account has it. `problem`: the account can't be used.
    """

    state: Literal["ready", "made", "ask", "elsewhere", "problem"]
    # The provider's id of it
    calendar_id: str | None = None
    candidates: list[Candidate] = []
    problem: ProblemView | None = None


async def set_up_jess_calendar(
    session: AsyncSession,
    client: SecretsClient,
    connection_id: UUID,
    answer: YourAnswer | None = None,
    *,
    move: bool = False,
) -> JessCalendarSetup:
    """
    Find the Jess calendar in this account, or make it: the same one, however often it is asked.

    With `move`, it takes the place of one whose account was removed, unless that account is back.
    """
    await refuse_while_read_only(session)
    # Two at once would each make one
    await session.execute(_LOCK)
    kept = await _kept(session)
    row = await read_row(session, connection_id)
    elsewhere = kept is not None and kept.account_id != row.account_id
    if kept is not None and elsewhere and not (move and await _is_gone(session, kept.account_id)):
        return JessCalendarSetup(state="elsewhere", calendar_id=kept.external_id)
    try:
        account = await signed_in(session, client, row)
        return await _Setup(session, client, account, row).run(kept, answer or YourAnswer())
    except ProviderError as error:
        return JessCalendarSetup(state="problem", problem=ProblemView.of(error))


async def jess_calendar(session: AsyncSession) -> WritableCalendar | None:
    """The Jess calendar, to write to. None before it is set up."""
    row = await _kept(session)
    return None if row is None else WritableCalendar(row.account_id, row.external_id, main=False)


async def holds_jess_calendar(session: AsyncSession, connection_id: UUID) -> bool:
    """Whether this account is the one that has the Jess calendar."""
    row = await _kept(session)
    return row is not None and row.account_id == (await read_row(session, connection_id)).account_id


async def main_calendar(session: AsyncSession, connection_id: UUID) -> WritableCalendar | None:
    """An account's main calendar, for travel time. None while the account was never read."""
    query = (
        select(Connection.account_id, CalendarRow.external_id)
        .join(CalendarRow, CalendarRow.connection_id == Connection.id)
        .where(Connection.id == connection_id, Connection.account_id.is_not(None), CalendarRow.main)
    )
    row = (await session.execute(query)).one_or_none()
    return None if row is None else WritableCalendar(row.account_id, row.external_id, main=True)


async def _kept(session: AsyncSession) -> JessCalendarRow | None:
    query = select(JessCalendarRow).execution_options(populate_existing=True)
    return (await session.execute(query)).scalar_one_or_none()


async def _is_gone(session: AsyncSession, account_id: str) -> bool:
    query = select(Connection.id).where(Connection.account_id == account_id).limit(1)
    return (await session.execute(query)).first() is None


class _Setup:
    def __init__(self, session: AsyncSession, client: SecretsClient, account: SignedInAccount, row: Connection) -> None:
        self._session = session
        self._client = client
        self._account = account
        self._connection_id = row.id
        self._provider = Provider(row.provider)
        self._calendars = calendars_through(client, account)

    async def run(self, kept: JessCalendarRow | None, answer: YourAnswer) -> JessCalendarSetup:
        read = await self._calendars.list_calendars()
        instance = await require_user(self._session)
        own = [each for each in read.calendars if each.role is Role.OWNER and not each.main]
        by_id = [each for each in own if kept is not None and each.external_id == kept.external_id]
        marked = [each for each in own if each.instance == instance]
        for each in [*by_id, *marked]:
            # `secrets` knows it already, or sees its mark or its name. From then on it needs neither
            if await self._told(each.external_id):
                return await self._keep("ready", each.external_id)
        candidates = [candidate for each in own if (candidate := _candidate(each)) is not None]
        chosen = next((each for each in candidates if each.calendar_id == answer.use), None)
        if chosen is not None and await self._told(chosen.calendar_id):
            return await self._keep("ready", chosen.calendar_id)
        if candidates and not answer.make_new:
            return JessCalendarSetup(state="ask", candidates=candidates)
        zone = await zone_or_utc(self._session)
        try:
            made = await self._calendars.make_jess_calendar(instance, zone.key)
        except WriteRefusedError:
            msg = "The broker refused to make the Jess calendar"
            raise RuntimeError(msg) from None
        # Listed with the others from now on
        after = await self._calendars.list_calendars()
        refused = events_refused(self._account)
        saved = SaveCalendars(
            connection_id=self._connection_id, read=after, problem=refused.problem if refused else None
        )
        await execute(self._session, saved, actor=Actor.JESS)
        # At once, while its mark is there for sure: you may edit its description
        await self._told(made)
        return await self._keep("made", made)

    async def _told(self, calendar_id: str) -> bool:
        """Tell `secrets` that this is the Jess calendar, which lets Jess write there. False: it can't be."""
        account = self._account
        asked = UseCalendar(
            user=account.user, connection=account.connection, secret_id=account.secret_id, calendar_id=calendar_id
        )
        try:
            await self._client.use_calendar(asked)
        except AddressNotAllowedError:
            return False
        return True

    async def _keep(self, state: Literal["ready", "made"], calendar_id: str) -> JessCalendarSetup:
        kept = KeepJessCalendar(provider=self._provider, account_id=self._account.account_id, external_id=calendar_id)
        await execute(self._session, kept, actor=Actor.JESS)
        return JessCalendarSetup(state=state, calendar_id=calendar_id)


def _candidate(calendar: Calendar) -> Candidate | None:
    if calendar.instance is not None:
        why = WhyAsk.ANOTHER_JESS
    elif calendar.name == JESS_CALENDAR_NAME:
        why = WhyAsk.NAME
    else:
        return None
    return Candidate(calendar_id=calendar.external_id, name=calendar.name, why=why)
