"""
What every adapter of `CalendarProvider` must do (tech §5.1): the same tests run against each.

An adapter's tests subclass `CalendarContract` and give it, for each situation, a provider in it.
"""

from abc import ABC, abstractmethod
from enum import StrEnum

import pytest

from jess.providers.calendars import CalendarProvider, Role
from jess.providers.problems import (
    Api,
    ApiSwitchedOffError,
    PermissionMissingError,
    Problem,
    ProviderError,
)
from shared.sign_in_contract import Permission

PROJECT = "123456789012"


class Situation(StrEnum):
    # An account with a main calendar, one it may write, a hidden one it reads and one shared as free or busy only
    CALENDARS = "calendars"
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

    @pytest.mark.parametrize(
        ("situation", "problem"),
        [
            (Situation.PERMISSION_MISSING, Problem.PERMISSION_MISSING),
            (Situation.API_SWITCHED_OFF, Problem.API_SWITCHED_OFF),
            (Situation.SIGN_IN_ENDED, Problem.SIGN_IN_ENDED),
            (Situation.RATE_LIMITED, Problem.RATE_LIMITED),
            (Situation.REFUSED_BY_ORGANIZATION, Problem.REFUSED_BY_ORGANIZATION),
            (Situation.UNREACHABLE, Problem.UNREACHABLE),
            (Situation.UNREADABLE, Problem.UNREACHABLE),
            # Never part of a list as if it were the whole
            (Situation.CUT_SHORT, Problem.UNREACHABLE),
        ],
    )
    async def test_each_failure_is_its_own_typed_problem(self, situation: Situation, problem: Problem) -> None:
        with pytest.raises(ProviderError) as failed:
            await self.provider(situation).list_calendars()

        assert failed.value.problem is problem
        if isinstance(failed.value, PermissionMissingError):
            assert failed.value.permission is Permission.CALENDARS_LIST
        if isinstance(failed.value, ApiSwitchedOffError):
            assert (failed.value.api, failed.value.project) == (Api.CALENDARS, PROJECT)
