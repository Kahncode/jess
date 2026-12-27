"""What the service answers when it refuses: a status and a code, never a value or a service's own words."""

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from jess_secrets.approvals import NoPasskeyError
from jess_secrets.bucket import BucketRefusedError
from jess_secrets.errors import (
    DamagedSecretError,
    EffectNotAllowedError,
    EgressNotAllowedError,
    EgressUnavailableError,
    InvalidValueError,
    NoAnswerError,
    NotBackedUpError,
    NotSentError,
    RefusedAddressError,
    RefusedHeaderError,
    RunRevokedError,
    SecretHeldError,
    SecretNotFoundError,
    TooRecentError,
    VaultClosedError,
    VaultError,
    WrongConnectionError,
)
from jess_secrets.fields import FieldClosedError
from jess_secrets.google.maps import MapsKeyRefusedError
from jess_secrets.google.oauth import SignInError
from jess_secrets.heartbeat import HeartbeatRefusedError
from jess_secrets.kit import WrongCodeError
from jess_secrets.passkeys import PasskeyRefusedError
from shared.effect_contract import EFFECT_NOT_ALLOWED
from shared.egress_contract import EGRESS_NOT_ALLOWED, EGRESS_UNAVAILABLE
from shared.forward_contract import RUN_REVOKED

# The status and the `error` code of each refusal
_REFUSALS: dict[type[VaultError], tuple[int, str]] = {
    SecretNotFoundError: (status.HTTP_404_NOT_FOUND, "not_found"),
    FieldClosedError: (status.HTTP_410_GONE, "field_closed"),
    # Another field brought it back first
    SecretHeldError: (status.HTTP_410_GONE, "field_closed"),
    InvalidValueError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_value"),
    TooRecentError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "too_recent"),
    WrongCodeError: (status.HTTP_422_UNPROCESSABLE_CONTENT, "wrong_code"),
    WrongConnectionError: (status.HTTP_403_FORBIDDEN, "wrong_connection"),
    RefusedAddressError: (status.HTTP_403_FORBIDDEN, "address_not_allowed"),
    RefusedHeaderError: (status.HTTP_403_FORBIDDEN, "header_not_allowed"),
    RunRevokedError: (status.HTTP_409_CONFLICT, RUN_REVOKED),
    EffectNotAllowedError: (status.HTTP_403_FORBIDDEN, EFFECT_NOT_ALLOWED),
    EgressNotAllowedError: (status.HTTP_403_FORBIDDEN, EGRESS_NOT_ALLOWED),
    EgressUnavailableError: (status.HTTP_503_SERVICE_UNAVAILABLE, EGRESS_UNAVAILABLE),
    NoAnswerError: (status.HTTP_502_BAD_GATEWAY, "no_answer"),
    NotSentError: (status.HTTP_502_BAD_GATEWAY, "not_sent"),
    NotBackedUpError: (status.HTTP_503_SERVICE_UNAVAILABLE, "not_backed_up"),
    NoPasskeyError: (status.HTTP_409_CONFLICT, "no_confirming_passkey"),
    PasskeyRefusedError: (status.HTTP_403_FORBIDDEN, "passkey_refused"),
    DamagedSecretError: (status.HTTP_503_SERVICE_UNAVAILABLE, "damaged_secret"),
}

_TEST_FAILED: dict[type[VaultError], str] = {
    BucketRefusedError: "bucket_refused",
    HeartbeatRefusedError: "heartbeat_refused",
    MapsKeyRefusedError: "maps_key_refused",
}


def add_refusals(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def _invalid(_request: Request, error: RequestValidationError) -> JSONResponse:
        # Where and what, never the input: the input may be the value
        fields = [{"loc": list(item["loc"]), "type": item["type"]} for item in error.errors()]
        return JSONResponse({"error": "invalid", "fields": fields}, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)

    @app.exception_handler(VaultClosedError)
    async def _closed(_request: Request, error: VaultClosedError) -> JSONResponse:
        return JSONResponse(
            {"error": "vault_cannot_open", "reason": error.state}, status_code=status.HTTP_503_SERVICE_UNAVAILABLE
        )

    @app.exception_handler(BucketRefusedError)
    @app.exception_handler(HeartbeatRefusedError)
    @app.exception_handler(MapsKeyRefusedError)
    async def _test_failed(
        _request: Request, error: BucketRefusedError | HeartbeatRefusedError | MapsKeyRefusedError
    ) -> JSONResponse:
        test = error.test.model_dump(mode="json")
        return JSONResponse(
            {"error": _TEST_FAILED[type(error)], "test": test}, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT
        )

    @app.exception_handler(SignInError)
    async def _sign_in_failed(_request: Request, error: SignInError) -> JSONResponse:
        answer = {"error": "sign_in_failed", "refusal": error.refusal, "connection": error.connection}
        return JSONResponse(answer, status_code=status.HTTP_409_CONFLICT)

    @app.exception_handler(VaultError)
    async def _refused(_request: Request, error: VaultError) -> JSONResponse:
        code, name = _REFUSALS[type(error)]
        return JSONResponse({"error": name}, status_code=code)
