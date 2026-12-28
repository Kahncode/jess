"""What `secrets` refuses or can't do, as errors with a code the app knows (`jess.commands.secrets.client`)."""

from http import HTTPStatus
from typing import Any

import httpx2

from jess.commands.layer import CommandError, NotFoundError
from jess.db.fencing import RunStoppedError
from shared.effect_contract import EFFECT_NOT_ALLOWED
from shared.egress_contract import EGRESS_NOT_ALLOWED, EGRESS_UNAVAILABLE
from shared.forward_contract import RUN_REVOKED
from shared.heartbeat_contract import HeartbeatTest
from shared.maps_contract import MapsKeyTest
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


class NoConfirmingPasskeyError(CommandError):
    code = "no_confirming_passkey"

    def __init__(self) -> None:
        super().__init__("None of your passkeys can confirm this: run `sudo jess setup-code` to create one that can")


class PasskeyRefusedError(CommandError):
    status = 403
    code = "passkey_refused"

    def __init__(self) -> None:
        super().__init__("The passkey's answer was refused, so nothing changed: try again")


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
    "no_confirming_passkey": NoConfirmingPasskeyError,
    "passkey_refused": PasskeyRefusedError,
}


def refusal(response: httpx2.Response) -> CommandError | RunStoppedError:
    """What `secrets` refused with, from its answer, already read. One it doesn't explain: the vault doesn't answer."""
    if (code := _code(response)) == BucketRefusedError.code:
        return BucketRefusedError(BucketTest.model_validate(response.json()["test"]))
    if code == HeartbeatRefusedError.code:
        return HeartbeatRefusedError(HeartbeatTest.model_validate(response.json()["test"]))
    if code == MapsKeyRefusedError.code:
        return MapsKeyRefusedError(MapsKeyTest.model_validate(response.json()["test"]))
    if code == SignInFailedError.code:
        failed = response.json()
        return SignInFailedError(SignInRefusal(failed["refusal"]), failed["connection"])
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
