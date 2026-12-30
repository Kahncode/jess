"""Every way a provider can fail (tech §5.1). An adapter raises one of these, never an error or words of its own."""

from enum import StrEnum
from typing import ClassVar

from shared.sign_in_contract import Permission


class Problem(StrEnum):
    """Stored with the connection (`connections.problem`): never rename one."""

    NOT_SIGNED_IN = "not_signed_in"
    # Revoked, expired, or the account's password changed: sign in again
    SIGN_IN_ENDED = "sign_in_ended"
    # The client ID or secret no longer works: replaced or deleted at the provider
    CLIENT_REFUSED = "client_refused"
    # Left unticked at the sign-in
    PERMISSION_MISSING = "permission_missing"
    API_SWITCHED_OFF = "api_switched_off"
    REFUSED_BY_ORGANIZATION = "refused_by_organization"
    RATE_LIMITED = "rate_limited"
    UNREACHABLE = "unreachable"
    # One calendar the account sees but may not read, or no longer. Never the connection's own problem
    CALENDAR_CLOSED = "calendar_closed"


# They pass by themselves: the connection isn't broken, and the next read may work
PASSING = frozenset({Problem.RATE_LIMITED, Problem.UNREACHABLE})
# They may be one calendar's alone: the account's others can still be read
OF_ONE_CALENDAR = frozenset({Problem.UNREACHABLE, Problem.CALENDAR_CLOSED})
# Of the sign-in itself: nothing of the account can be read
OF_THE_SIGN_IN = frozenset(
    {Problem.NOT_SIGNED_IN, Problem.SIGN_IN_ENDED, Problem.CLIENT_REFUSED, Problem.REFUSED_BY_ORGANIZATION}
)
# The connection is broken until something is done about them
LASTING = frozenset(Problem) - PASSING - OF_ONE_CALENDAR


class Api(StrEnum):
    """A part of the provider that is switched on by itself."""

    CALENDARS = "calendars"
    CONTACTS = "contacts"
    MAIL = "mail"
    FILES = "files"


class ProviderError(Exception):
    problem: ClassVar[Problem]


class NotSignedInError(ProviderError):
    problem = Problem.NOT_SIGNED_IN


class SignInEndedError(ProviderError):
    problem = Problem.SIGN_IN_ENDED


class ClientRefusedError(ProviderError):
    problem = Problem.CLIENT_REFUSED


class PermissionMissingError(ProviderError):
    problem = Problem.PERMISSION_MISSING

    def __init__(self, permission: Permission) -> None:
        super().__init__(permission.value)
        self.permission = permission


class ApiSwitchedOffError(ProviderError):
    """`project`: the number of the provider's project to switch it on in, for a link to the right page."""

    problem = Problem.API_SWITCHED_OFF

    def __init__(self, api: Api, project: str) -> None:
        super().__init__(f"{api} in {project}")
        self.api = api
        self.project = project


class RefusedByOrganizationError(ProviderError):
    problem = Problem.REFUSED_BY_ORGANIZATION


class RateLimitedError(ProviderError):
    """`retry_after`: the seconds the provider asked to wait, None when it didn't say."""

    problem = Problem.RATE_LIMITED

    def __init__(self, retry_after: int | None = None) -> None:
        super().__init__()
        self.retry_after = retry_after


class UnreachableError(ProviderError):
    """No answer, or none that can be read."""

    problem = Problem.UNREACHABLE


class CalendarClosedError(ProviderError):
    problem = Problem.CALENDAR_CLOSED
