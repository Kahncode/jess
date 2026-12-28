"""What `secrets` refuses or can't do, as errors with a code the app knows (`jess.commands.secrets.client`)."""

from collections.abc import Callable
from http import HTTPStatus
from typing import Any

import httpx2
from pydantic import BaseModel

from jess.commands.layer import CommandError, NotFoundError
from jess.db.fencing import RunStoppedError
from shared.effect_contract import EFFECT_NOT_ALLOWED
from shared.egress_contract import EGRESS_NOT_ALLOWED, EGRESS_UNAVAILABLE
from shared.forward_contract import RUN_REVOKED
from shared.heartbeat_contract import HeartbeatTest
from shared.maps_contract import MapsKeyTest
from shared.mcp_contract import MCP_REFUSED, McpRefusal, Way
from shared.secrets_contract import BucketTest
from shared.sign_in_contract import SignInRefusal


class SecretsUnavailableError(CommandError):
    status = 503
    code = "secrets_unavailable"

    def __init__(self) -> None:
        super().__init__("The vault doesn't answer, so nothing was saved or changed")


class SecretsLostError(SecretsUnavailableError):
    """The vault stopped answering once it had the request: it may have sent it on."""


class VaultCannotOpenError(CommandError):
    status = 503
    code = "vault_cannot_open"

    def __init__(self) -> None:
        super().__init__("The vault can't be opened, so nothing was saved or changed")


class VaultNotBackedUpError(CommandError):
    status = 503
    code = "not_backed_up"

    def __init__(self) -> None:
        super().__init__("The vault's snapshot could not be written: its last ones are still there")


class SecretNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such secret")


class FieldClosedError(CommandError):
    status = 410
    code = "field_closed"

    def __init__(self) -> None:
        super().__init__("This field took a value already, or waited too long: open another")


class InvalidValueError(CommandError):
    status = 422
    code = "invalid_value"

    def __init__(self) -> None:
        super().__init__("I can't save this: it is empty, too long, or not what I asked for")


class WrongCodeError(CommandError):
    status = 422
    code = "wrong_code"

    def __init__(self) -> None:
        super().__init__("This isn't the check code of the current recovery kit")


class BucketRefusedError(CommandError):
    """The backup bucket failed its test (tech §2.8): what each check found is in `test`, and nothing was saved."""

    status = 422
    code = "bucket_refused"

    def __init__(self, test: BucketTest) -> None:
        super().__init__("The bucket failed its test, so it wasn't saved")
        self.test = test

    def details(self) -> dict[str, Any]:
        return {"test": self.test.model_dump(mode="json")}


class HeartbeatRefusedError(CommandError):
    """A test ping to the heartbeat service didn't arrive (tech §1.15): `test` says which, and nothing was saved."""

    status = 422
    code = "heartbeat_refused"

    def __init__(self, test: HeartbeatTest) -> None:
        super().__init__("A test ping didn't arrive, so the addresses weren't saved")
        self.test = test

    def details(self) -> dict[str, Any]:
        return {"test": self.test.model_dump(mode="json")}


class MapsKeyRefusedError(CommandError):
    """The Google Maps key failed its test (tech §5.1): `test` says what is missing, and it wasn't saved."""

    status = 422
    code = "maps_key_refused"

    def __init__(self, test: MapsKeyTest) -> None:
        super().__init__("The Google Maps key failed its test, so it wasn't saved")
        self.test = test

    def details(self) -> dict[str, Any]:
        return {"test": self.test.model_dump(mode="json")}


class AddressNotAllowedError(CommandError):
    """The broker doesn't let this request out (tech §1.5): nothing was sent."""

    status = 403
    code = "address_not_allowed"

    def __init__(self) -> None:
        super().__init__("The vault doesn't let Jess send this, so nothing was sent")


class EffectNotAllowedError(CommandError):
    """The vault has neither a yes of yours for this very action nor a rule that covers it (tech §1.5): nothing was sent."""

    status = 403
    code = EFFECT_NOT_ALLOWED

    def __init__(self) -> None:
        super().__init__("The vault has no yes of yours for this, so nothing was sent")


class EgressNotAllowedError(CommandError):
    """The vault doesn't give this run that way out of the sandbox, or one of its keys (tech §1.4): it gets none."""

    status = 403
    code = EGRESS_NOT_ALLOWED

    def __init__(self) -> None:
        super().__init__("The vault doesn't let this run reach what it asked for")


class EgressUnavailableError(CommandError):
    """The keys of the sandbox's proxy aren't on this server."""

    status = 503
    code = EGRESS_UNAVAILABLE

    def __init__(self) -> None:
        super().__init__("The sandbox has no way out on this server, so the run reaches nothing")


class NoAnswerError(CommandError):
    status = 502
    code = "no_answer"

    def __init__(self) -> None:
        super().__init__("The service this key is for didn't answer")


class NotSentError(NoAnswerError):
    """The service couldn't be reached, so it never got the request."""


class SignInFailedError(CommandError):
    """A sign-in at a provider, or a request with one, was refused (tech §5.1). `connection`: whose, once known."""

    code = "sign_in_failed"

    def __init__(self, refusal: SignInRefusal, connection: str | None = None) -> None:
        super().__init__("The sign-in didn't work, so nothing was saved or changed")
        self.refusal = refusal
        self.connection = connection

    def details(self) -> dict[str, Any]:
        return {"refusal": self.refusal.value}


class ServerRefusedError(CommandError):
    """An MCP server, or its sign-in, refused (tech §5.2). `ways`: how to sign in that are left. `connection`: whose, once known."""

    code = MCP_REFUSED

    def __init__(self, refusal: McpRefusal, connection: str | None = None, ways: tuple[Way, ...] = ()) -> None:
        super().__init__(_SERVER_SAYS[refusal])
        self.refusal, self.connection, self.ways = refusal, connection, ways

    def details(self) -> dict[str, Any]:
        return {"refusal": self.refusal.value, "ways": [each.value for each in self.ways]}


class WrongConnectionError(CommandError):
    """The vault knows no such connection, so nothing was sent."""

    code = "wrong_connection"

    def __init__(self) -> None:
        super().__init__("The vault doesn't know this connection, so nothing was sent")


_SERVER_SAYS = {
    McpRefusal.NOT_A_SERVER: "Nothing at this address speaks MCP",
    McpRefusal.NO_SIGN_IN: "This service doesn't say how to sign in: a key is the way left",
    McpRefusal.REGISTRATION_REFUSED: "This service doesn't let Jess register itself: use a key, or an app you make there",
    McpRefusal.CLIENT_REFUSED: "The service refuses the app's client ID or secret, or there is none yet",
    McpRefusal.STATE_REFUSED: "This sign-in was used already, or waited too long: start again",
    McpRefusal.CANCELLED: "The sign-in was cancelled",
    McpRefusal.SIGN_IN_REFUSED: "The service refused the sign-in",
    McpRefusal.ENDED: "The sign-in to this service ended: sign in again",
    McpRefusal.KEY_REFUSED: "The service refuses this key",
    McpRefusal.NO_ADDRESS: "I don't know my own address, so a service can't send you back",
    McpRefusal.NOT_SIGNED_IN: "This service isn't signed in to yet",
}
_ERRORS: dict[str, type[CommandError]] = {
    "vault_cannot_open": VaultCannotOpenError,
    "not_backed_up": VaultNotBackedUpError,
    "not_found": SecretNotFoundError,
    "field_closed": FieldClosedError,
    "invalid_value": InvalidValueError,
    "wrong_code": WrongCodeError,
    EFFECT_NOT_ALLOWED: EffectNotAllowedError,
    EGRESS_NOT_ALLOWED: EgressNotAllowedError,
    EGRESS_UNAVAILABLE: EgressUnavailableError,
    "no_answer": NoAnswerError,
    "not_sent": NotSentError,
    "address_not_allowed": AddressNotAllowedError,
    "wrong_connection": WrongConnectionError,
}


# What failed a test, with what each check found
_TESTS: dict[str, tuple[Callable[[Any], CommandError], type[BaseModel]]] = {
    BucketRefusedError.code: (BucketRefusedError, BucketTest),
    HeartbeatRefusedError.code: (HeartbeatRefusedError, HeartbeatTest),
    MapsKeyRefusedError.code: (MapsKeyRefusedError, MapsKeyTest),
}


def refusal(response: httpx2.Response) -> CommandError | RunStoppedError:
    """What `secrets` refused with, from its answer, already read. One it doesn't explain: the vault doesn't answer."""
    if (code := _code(response)) in _TESTS:
        failed, test = _TESTS[code]
        return failed(test.model_validate(response.json()["test"]))
    if code == SignInFailedError.code:
        failed = response.json()
        return SignInFailedError(SignInRefusal(failed["refusal"]), failed["connection"])
    if code == MCP_REFUSED:
        said = response.json()
        return ServerRefusedError(McpRefusal(said["refusal"]), said["connection"], tuple(map(Way, said["ways"])))
    if code == RUN_REVOKED:
        return RunStoppedError()
    return _ERRORS.get(code, SecretsUnavailableError)()


def _code(response: httpx2.Response) -> str:
    if response.status_code == HTTPStatus.UNAUTHORIZED:
        return ""
    try:
        return str(response.json().get("error"))
    except ValueError, AttributeError:
        return ""
