"""What a Google answer means: its content, or one of Jess's typed problems. Google's own words go no further."""

from http import HTTPStatus

from pydantic import BaseModel, ValidationError

from jess.providers.link import Answer
from jess.providers.problems import (
    Api,
    ApiSwitchedOffError,
    PermissionMissingError,
    ProviderError,
    RateLimitedError,
    RefusedByOrganizationError,
    SignInEndedError,
    UnreachableError,
)
from shared.core.logging import get_logger
from shared.sign_in_contract import Permission

# Google gives the reason in `details` (its newer form), in `errors` (the older), or in both
_SWITCHED_OFF = frozenset({"SERVICE_DISABLED", "accessNotConfigured"})
_NOT_GRANTED = frozenset({"ACCESS_TOKEN_SCOPE_INSUFFICIENT", "insufficientPermissions"})
_TOO_MANY = frozenset(
    {"RATE_LIMIT_EXCEEDED", "rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded", "dailyLimitExceeded"}
)
_ORGANIZATION = frozenset({"domainPolicy", "ACCESS_BLOCKED_BY_ADMIN", "admin_policy_enforced"})


class _Reason(BaseModel):
    reason: str = ""


class _Error(BaseModel):
    details: list[_Reason] = []
    errors: list[_Reason] = []


class _Refused(BaseModel):
    error: _Error


def body_of(answer: Answer) -> bytes | None:
    """What Google answered, None when it refused. With none of the fields asked for to give, it says 204, without a body."""
    if answer.status == HTTPStatus.NO_CONTENT:
        return b"{}"
    return answer.body if answer.status == HTTPStatus.OK else None


def read[T: BaseModel](answer: Answer, content: type[T], *, api: Api, needs: Permission, project: str) -> T:
    """The answer's content. `needs`: the permission the request rests on, named when it is missing."""
    if (given := body_of(answer)) is not None:
        try:
            return content.model_validate_json(given)
        except ValidationError as error:
            # Where, never what: the content is the user's
            places = [".".join(str(part) for part in each["loc"]) for each in error.errors(include_input=False)]
            get_logger().warning("A Google answer couldn't be read", api=api, places=places[:5])
            raise UnreachableError from None
    raise _problem(answer, api=api, needs=needs, project=project)


def _problem(answer: Answer, *, api: Api, needs: Permission, project: str) -> ProviderError:
    reasons = _reasons(answer.body)
    if answer.status == HTTPStatus.UNAUTHORIZED:
        return SignInEndedError()
    if reasons & _SWITCHED_OFF:
        return ApiSwitchedOffError(api, project)
    if reasons & _NOT_GRANTED:
        return PermissionMissingError(needs)
    if answer.status == HTTPStatus.TOO_MANY_REQUESTS or reasons & _TOO_MANY:
        return RateLimitedError(answer.retry_after)
    if reasons & _ORGANIZATION:
        return RefusedByOrganizationError()
    get_logger().warning("Google refused a request", api=api, status=answer.status, reasons=sorted(reasons)[:5])
    return UnreachableError()


def _reasons(body: bytes) -> set[str]:
    try:
        error = _Refused.model_validate_json(body).error
    except ValidationError:
        return set()
    return {each.reason for each in [*error.details, *error.errors] if each.reason}
