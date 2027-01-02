"""
Each way a model's call can fail, as an error with a code: never the provider's own words, which nothing checked.

Some have the next model of the list take over (D212), and have what failed rest: `passes_on` says which.
"""

from collections.abc import Iterator
from datetime import datetime
from http import HTTPStatus
from typing import Any, Literal

from pydantic_ai.exceptions import ModelAPIError, ModelHTTPError, UnexpectedModelBehavior

from jess.commands.costs.limits import Limit, dollars
from jess.commands.layer import CommandError
from jess.db.fencing import RunStoppedError


class ModelCallError(CommandError):
    """A call that gave no whole answer. `again`: the same call may work later, with nothing changed."""

    code = "model_failed"
    status = 502
    again = False
    # The next model of the list goes on, and until it can answer again what rests is: that model, or all its place
    # gives. `nothing`: only this request goes to the next. None: no other model would do better
    passes_on: Literal["model", "place", "nothing"] | None = None
    # The reset its place gave, if any
    reset: datetime | None = None


class NoModelPickedError(ModelCallError):
    status = 409
    code = "no_model"

    def __init__(self) -> None:
        super().__init__("Pick the models I use first, in Settings, Tools and models")


class NoSpeechModelError(ModelCallError):
    status = 409
    code = "no_speech_model"

    def __init__(self) -> None:
        super().__init__("OpenRouter lists no model that turns speech into text and keeps nothing of it")


class NoModelKeyError(ModelCallError):
    status = 409
    code = "no_model_key"

    def __init__(self) -> None:
        super().__init__("I have no place to get a model from, or my vault lost its key: Settings, Tools and models")


class ModelGoneError(ModelCallError):
    status = 409
    code = "model_gone"
    passes_on = "model"

    def __init__(self, label: str) -> None:
        super().__init__(f"{label} no longer offers this model: pick another")


class ModelUnlistedError(ModelGoneError):
    """It has no known price any more, so nothing was sent."""

    passes_on = "nothing"


class OverLimitError(ModelCallError):
    """A background run's call, at a limit: nothing was sent."""

    status = 409
    code = "over_limit"

    def __init__(self, limit: Limit) -> None:
        super().__init__(f"This would go over the ${dollars(limit.amount)} a month you set, so I didn't do it")
        self.limit = limit

    def details(self) -> dict[str, Any]:
        return {"target": self.limit.target.model_dump(mode="json")}


class ModelKeyRefusedError(ModelCallError):
    code = "model_key_refused"
    passes_on = "place"

    def __init__(self, label: str) -> None:
        super().__init__(f"{label} refuses my key")


class NoCreditError(ModelCallError):
    code = "no_credit"
    passes_on = "place"

    def __init__(self, label: str) -> None:
        super().__init__(f"Your {label} account, or its key, has no credit left")


class ModelBusyError(ModelCallError):
    code = "model_busy"
    again = True
    passes_on = "model"

    def __init__(self) -> None:
        super().__init__("The model has too many requests right now")


class RequestRefusedError(ModelCallError):
    """Too long, against the provider's rules, or something it can't do."""

    code = "request_refused"

    def __init__(self) -> None:
        super().__init__("The model refused this request")


class ModelDownError(ModelCallError):
    code = "model_down"
    again = True
    passes_on = "model"

    def __init__(self) -> None:
        super().__init__("The model doesn't answer")


class PlaceDownError(ModelDownError):
    """It couldn't be reached at all, so none of its models can."""

    passes_on = "place"


class ModelsRestError(ModelCallError):
    """None of the list can answer now. `until`: when the first can again; `at`, in words, where you are."""

    status = 503
    code = "models_rest"
    again = True

    def __init__(self, until: datetime, at: str) -> None:
        super().__init__(f"My models are at their limit, or down. The first is back at {at}")
        self.until = until

    def details(self) -> dict[str, Any]:
        return {"until": self.until.isoformat()}


class VaultUnreachableError(ModelCallError):
    status = 503
    code = "vault_unreachable"
    again = True

    def __init__(self) -> None:
        super().__init__("My vault, which holds the key, doesn't answer")


class AnswerCutError(ModelCallError):
    """The answer stopped in the middle."""

    code = "answer_cut"
    again = True
    passes_on = "nothing"

    def __init__(self) -> None:
        super().__init__("The model's answer was cut")


class UnreadableAnswerError(ModelCallError):
    code = "unreadable_answer"
    again = True

    def __init__(self) -> None:
        super().__init__("The model's answer makes no sense")


class InvalidOutputError(ModelCallError):
    """What it wrote doesn't hold, and again when asked once more (tech §4.2)."""

    code = "invalid_output"
    again = True

    def __init__(self) -> None:
        super().__init__("The model's answer isn't one I can use, twice in a row")


class TooManyStepsError(ModelCallError):
    code = "too_many_steps"

    def __init__(self) -> None:
        super().__init__("This took more steps than I allow myself")


def of_status(status: int, label: str) -> ModelCallError:
    """The failure an error's status stands for, as most places give them."""
    match status:
        case HTTPStatus.UNAUTHORIZED:
            return ModelKeyRefusedError(label)
        case HTTPStatus.PAYMENT_REQUIRED:
            return NoCreditError(label)
        case HTTPStatus.NOT_FOUND:
            return ModelGoneError(label)
        case HTTPStatus.TOO_MANY_REQUESTS:
            return ModelBusyError()
        case HTTPStatus.REQUEST_TIMEOUT:
            return ModelDownError()
        case _:
            return ModelDownError() if status >= HTTPStatus.INTERNAL_SERVER_ERROR else RequestRefusedError()


def _causes(error: BaseException | None) -> Iterator[BaseException]:
    seen: set[int] = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        yield error
        error = error.__cause__ or error.__context__


def failure_of(error: ModelAPIError | UnexpectedModelBehavior, label: str) -> ModelCallError | RunStoppedError:
    """What went wrong, from what the model library raised: ours when it wrapped one, a run's stop included."""
    for cause in _causes(error):
        if isinstance(cause, ModelCallError | RunStoppedError):
            return cause
    if isinstance(error, ModelHTTPError):
        return of_status(error.status_code, label)
    return UnreadableAnswerError()
