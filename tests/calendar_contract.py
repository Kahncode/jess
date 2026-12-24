"""
What every adapter of `CalendarProvider` must do (tech §5.1): the same tests run against each.

An adapter's tests subclass `CalendarContract` and give it, for each situation, a provider in it.
"""

from abc import ABC, abstractmethod
from datetime import UTC, date, datetime, timedelta, timezone
from enum import StrEnum

import pytest

from jess.providers.calendars import CalendarProvider, Role
from jess.providers.events import CalendarEvent, EventKind, EventStatus, Period, Reply, TokenRefusedError
from jess.providers.problems import (
    Api,
    ApiSwitchedOffError,
    PermissionMissingError,
    Problem,
    ProviderError,
)
from shared.sign_in_contract import Permission

PROJECT = "123456789012"
MAIN = "alex.example@gmail.com"
BRUSSELS = timezone(timedelta(hours=1))
PERIOD = Period(starts_at=datetime(2026, 12, 1, tzinfo=UTC), ends_at=datetime(2027, 12, 1, tzinfo=UTC))


class Situation(StrEnum):
    # An account with a main calendar, one it may write, a hidden one it reads and one shared as free or busy only
    CALENDARS = "calendars"
    # Its main calendar's events, on two pages: one of yours, an invitation declined, whole days shown as free, an
    # absence, one made by Jess and one from a mail. Then, since the token `sync-1`, the first one moved and the whole
    # days deleted. The token `sync-0` is too old
    EVENTS = "events"
    # One calendar the account may not read
    CALENDAR_CLOSED = "calendar_closed"
    # An answer that isn't the provider's own
    UNREADABLE = "unreadable"
    # A list whose second page fails
    CUT_SHORT = "cut_short"
    PERMISSION_MISSING = "permission_missing"
    API_SWITCHED_OFF = "api_switched_off"
    SIGN_IN_ENDED = "sign_in_ended"
    RATE_LIMITED = "rate_limited"
    REFUSED_BY_ORGANIZATION = "refused_by_organization"
    UNREACHABLE = "unreachable"


FAILURES = [
    (Situation.PERMISSION_MISSING, Problem.PERMISSION_MISSING),
    (Situation.API_SWITCHED_OFF, Problem.API_SWITCHED_OFF),
    (Situation.SIGN_IN_ENDED, Problem.SIGN_IN_ENDED),
    (Situation.RATE_LIMITED, Problem.RATE_LIMITED),
    (Situation.REFUSED_BY_ORGANIZATION, Problem.REFUSED_BY_ORGANIZATION),
    (Situation.UNREACHABLE, Problem.UNREACHABLE),
    (Situation.UNREADABLE, Problem.UNREACHABLE),
    # Never part of a list as if it were the whole
    (Situation.CUT_SHORT, Problem.UNREACHABLE),
]


class CalendarContract(ABC):
    @abstractmethod
    def provider(self, situation: Situation) -> CalendarProvider:
        """The adapter, in this situation, for an app of `PROJECT`."""

    async def test_every_calendar_is_listed_with_its_role_and_color_and_one_main(self) -> None:
        read = await self.provider(Situation.CALENDARS).list_calendars()

        roles = [calendar.role for calendar in read.calendars]
        assert sorted(roles) == sorted([Role.OWNER, Role.WRITER, Role.READER, Role.FREE_BUSY])
        (main,) = [calendar for calendar in read.calendars if calendar.main]
        assert main.role is Role.OWNER
        assert read.address
        assert len({calendar.external_id for calendar in read.calendars}) == len(read.calendars)
        assert all(calendar.color for calendar in read.calendars)

    @pytest.mark.parametrize(("situation", "problem"), FAILURES)
    async def test_each_failure_is_its_own_typed_problem(self, situation: Situation, problem: Problem) -> None:
        with pytest.raises(ProviderError) as failed:
            await self.provider(situation).list_calendars()

        assert failed.value.problem is problem
        if isinstance(failed.value, PermissionMissingError):
            assert failed.value.permission is Permission.CALENDARS_LIST
        if isinstance(failed.value, ApiSwitchedOffError):
            assert (failed.value.api, failed.value.project) == (Api.CALENDARS, PROJECT)

    async def test_events_are_typed_with_who_wrote_them_and_your_answer(self) -> None:
        read = await self.provider(Situation.EVENTS).read_events(MAIN, PERIOD)

        dentist, weekly, trip, away, block, flight = read.events
        assert (read.token, read.removed) == ("sync-1", ())
        assert dentist == CalendarEvent(
            external_id="dentist1",
            uid="dentist1@google.com",
            title="Dentist",
            description="Bring the card",
            place="1 Example Street",
            starts_at=datetime(2027, 1, 4, 9, tzinfo=BRUSSELS),
            ends_at=datetime(2027, 1, 4, 9, 30, tzinfo=BRUSSELS),
            busy=True,
            status=EventStatus.CONFIRMED,
            etag='"dentist1"',
            link="https://www.google.com/calendar/event?eid=ZGVudGlzdDEgYWxleC5leGFtcGxlQG0",
            author=MAIN,
            organizer=MAIN,
        )
        assert (weekly.series_id, weekly.uid, weekly.reply) == ("weekly1", "weekly1@google.com", Reply.DECLINED)
        assert (weekly.author, weekly.organizer, weekly.guests_can_edit) == ("sam@example.org", "sam@example.org", True)
        assert (trip.starts_on, trip.ends_on, trip.starts_at) == (date(2027, 1, 8), date(2027, 1, 11), None)
        assert (trip.busy, trip.status) == (False, EventStatus.TENTATIVE)
        assert [each.kind for each in (away, block, flight)] == [
            EventKind.OUT_OF_OFFICE,
            EventKind.NORMAL,
            EventKind.FROM_MAIL,
        ]
        assert [each.made_by_jess for each in read.events] == [False, False, False, False, True, False]

    async def test_changes_say_what_moved_and_what_was_deleted_and_an_old_token_is_refused(self) -> None:
        provider = self.provider(Situation.EVENTS)

        changes = await provider.read_changes(MAIN, "sync-1")

        assert [(each.external_id, each.starts_at) for each in changes.events] == [
            ("dentist1", datetime(2027, 1, 6, 9, tzinfo=BRUSSELS))
        ]
        assert (changes.removed, changes.token) == (("trip1",), "sync-2")
        with pytest.raises(TokenRefusedError):
            await provider.read_changes(MAIN, "sync-0")

    @pytest.mark.parametrize(
        ("situation", "problem"), [*FAILURES, (Situation.CALENDAR_CLOSED, Problem.CALENDAR_CLOSED)]
    )
    async def test_events_that_cannot_be_read_are_a_typed_problem(self, situation: Situation, problem: Problem) -> None:
        with pytest.raises(ProviderError) as failed:
            await self.provider(situation).read_events(MAIN, PERIOD)

        assert failed.value.problem is problem
        if isinstance(failed.value, PermissionMissingError):
            assert failed.value.permission is Permission.EVENTS_READ
