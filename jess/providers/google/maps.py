"""What an answer of Google Maps means, of the Places and Routes APIs alike: its content, or a typed problem."""

from http import HTTPStatus

from pydantic import BaseModel, ValidationError

from jess.providers.link import Answer
from jess.providers.problems import ClientRefusedError, RateLimitedError, UnreachableError
from shared.core.logging import get_logger

_REFUSED = frozenset({HTTPStatus.BAD_REQUEST, HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN})


def read_maps[T: BaseModel](answer: Answer, content: type[T]) -> T:
    if answer.status == HTTPStatus.OK:
        try:
            return content.model_validate_json(answer.body)
        except ValidationError:
            get_logger().warning("An answer of Google Maps couldn't be read", content=content.__name__)
            raise UnreachableError from None
    get_logger().warning("Google Maps refused a request", status=answer.status)
    if answer.status == HTTPStatus.TOO_MANY_REQUESTS:
        raise RateLimitedError(answer.retry_after)
    # A key that is wrong is a bad request to Google, one without billing or its API a forbidden one
    raise ClientRefusedError if answer.status in _REFUSED else UnreachableError
