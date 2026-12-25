"""
Jess's calls to the `secrets` container (tech §1.2), with its service credential.

A value only passes through `save`, from the page to `secrets`: it is never parsed, logged, hashed or stored here.
"""

import asyncio
import copy
from collections.abc import Callable
from http import HTTPStatus
from typing import Any, ClassVar, Self
from uuid import UUID

import httpx2
from pydantic import AwareDatetime, TypeAdapter

from jess.commands.layer import CommandError
from jess.commands.secrets.refusals import (
    AddressNotAllowedError,
    BucketRefusedError,
    FieldClosedError,
    HeartbeatRefusedError,
    InvalidValueError,
    MapsKeyRefusedError,
    NoAnswerError,
    NoConfirmingPasskeyError,
    PasskeyRefusedError,
    SecretNotFoundError,
    SecretsUnavailableError,
    SignInFailedError,
    VaultCannotOpenError,
    VaultNotBackedUpError,
    WrongCodeError,
)
from jess.db.fencing import RunStoppedError
from jess.settings import SecretsSettings
from shared.approval_contract import AskApproval, NewPasskey, PasskeyAnswer, Question, Trusted
from shared.calendar_contract import UseCalendar
from shared.core.logging import forward_request_id
from shared.heartbeat_contract import Heartbeat, HeartbeatTest, HeartbeatView
from shared.maps_contract import MapsKeyTest
from shared.secrets_contract import (
    RUN_REVOKED,
    VALUE_MEDIA_TYPE,
    BucketTest,
    BucketView,
    CheckCode,
    Cleanup,
    CleanupView,
    ForwardRequest,
    ForwardResponse,
    Held,
    OldBackups,
    OpenedField,
    OpenField,
    OpenReplacement,
    OpenSetup,
    RecoveryKit,
    RevokeRun,
    RunLease,
    Saved,
    SecretDetails,
    SecretEvent,
)
from shared.sign_in_contract import (
    FinishSignIn,
    OpenClient,
    SignedInAccount,
    SignInRefusal,
    StartedSignIn,
    StartSignIn,
)

_TIMEOUT_SECONDS = 10
# `secrets` answers these once the bucket did, or after a minute without an answer from it
_BUCKET_TIMEOUT_SECONDS = 75
# Longer than a sign waits for the heartbeat service
_SIGN_SECONDS = 20
# Longer than `secrets` waits for a provider to exchange a code
_SIGN_IN_SECONDS = 30
# Longer than the broker waits for the service, after refreshing a sign-in
_FORWARD_SECONDS = 90
_HELD: TypeAdapter[list[Held]] = TypeAdapter(list[Held])
_HEARTBEAT: TypeAdapter[HeartbeatView | None] = TypeAdapter(HeartbeatView | None)
_EVENTS: TypeAdapter[list[SecretEvent]] = TypeAdapter(list[SecretEvent])


class SecretsClient:
    _ERRORS: ClassVar[dict[str, type[CommandError]]] = {
        "vault_cannot_open": VaultCannotOpenError,
        "not_backed_up": VaultNotBackedUpError,
        "not_found": SecretNotFoundError,
        "field_closed": FieldClosedError,
        "invalid_value": InvalidValueError,
        "wrong_code": WrongCodeError,
        "no_answer": NoAnswerError,
        "address_not_allowed": AddressNotAllowedError,
        "no_confirming_passkey": NoConfirmingPasskeyError,
        "passkey_refused": PasskeyRefusedError,
    }

    def __init__(self, settings: SecretsSettings, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        """`transport`: tests give the service itself."""
        self._token_file = settings.token_file
        self._lease: Callable[[], RunLease] | None = None
        self._client = httpx2.AsyncClient(
            base_url=str(settings.url or ""),
            trust_env=False,
            transport=transport,
            event_hooks={"request": [forward_request_id]},
        )

    def for_run(self, lease: Callable[[], RunLease]) -> Self:
        """The same client for a run: each request it has sent names the run's lease as it is then, which `secrets` checks."""
        mine = copy.copy(self)
        mine._lease = lease  # noqa: SLF001 - a copy of this one
        return mine

    def outside_run(self) -> Self:
        mine = copy.copy(self)
        mine._lease = None  # noqa: SLF001
        return mine

    @property
    def in_run(self) -> bool:
        return self._lease is not None

    async def revoke_run(self, run: RevokeRun) -> None:
        """Have `secrets` refuse whatever this run still asks for with this token, or an older one."""
        await self._call("POST", "/runs/revoke", body=run.model_dump_json())

    async def close(self) -> None:
        await self._client.aclose()

    async def open_field(self, user: UUID, secret: SecretDetails, secret_id: UUID | None = None) -> OpenedField:
        """`secret_id`: of a secret the vault lost, which comes back under it."""
        body = OpenField(user=user, secret=secret, id=secret_id).model_dump_json()
        return OpenedField.model_validate_json(await self._call("POST", "/fields", body=body))

    async def open_replacement(self, user: UUID, secret_id: UUID, expires_at: AwareDatetime | None) -> OpenedField:
        body = OpenReplacement(user=user, expires_at=expires_at).model_dump_json()
        return OpenedField.model_validate_json(await self._call("POST", f"/secrets/{secret_id}/fields", body=body))

    async def save(self, token: str, content: bytes) -> UUID:
        """Pass a secure field's value on, as it came. The id of the secret it is for."""
        path = f"/fields/{token}"
        # A bucket is tested before it is saved
        answer = await self._call("POST", path, body=content, media_type=VALUE_MEDIA_TYPE, wait=_BUCKET_TIMEOUT_SECONDS)
        return Saved.model_validate_json(answer).id

    async def delete(self, user: UUID, secret_id: UUID) -> None:
        await self._call("DELETE", f"/secrets/{secret_id}?user={user}")

    async def held(self, user: UUID) -> list[Held]:
        """Which of the user's secrets the vault holds."""
        return _HELD.validate_json(await self._call("GET", f"/secrets?user={user}"))

    async def forward(self, request: ForwardRequest) -> ForwardResponse:
        """
        Send a request with a secret, through the broker (tech §1.5). The service's answer, whatever its status.

        Raises `RunStoppedError` when it is for a run that was stopped or whose lease expired.
        """
        if self._lease is not None:
            request = request.model_copy(update={"run": self._lease()})
        return ForwardResponse.model_validate_json(
            await self._call("POST", "/forward", body=request.model_dump_json(), wait=_FORWARD_SECONDS)
        )

    async def use_calendar(self, asked: UseCalendar) -> None:
        """Pass your yes on: this calendar is the Jess calendar. AddressNotAllowedError: it can't be."""
        await self._call("POST", "/jess-calendar", body=asked.model_dump_json(), wait=_FORWARD_SECONDS)

    async def events(self, after: int) -> list[SecretEvent]:
        return _EVENTS.validate_json(await self._call("GET", f"/events?after={after}"))

    async def forget_events(self, up_to: int) -> None:
        await self._call("DELETE", f"/events?up_to={up_to}")

    async def back_up(self) -> None:
        """Have `secrets` write tonight's snapshot of the vault, and of the heartbeat's addresses (tech §2.8)."""
        await self._call("POST", "/backup")

    async def open_bucket_field(self, user: UUID, secret_id: UUID | None = None) -> OpenedField:
        """`secret_id`: of a bucket's key the vault lost, which comes back under it."""
        body = OpenSetup(user=user, id=secret_id).model_dump_json()
        return OpenedField.model_validate_json(await self._call("POST", "/bucket/fields", body=body))

    async def bucket(self, user: UUID) -> BucketView:
        """Your backup bucket, never its key. SecretNotFoundError: none is set up."""
        return BucketView.model_validate_json(await self._call("GET", f"/bucket?user={user}"))

    async def copy_to_bucket(self, user: UUID) -> BucketView:
        """Have `secrets` copy the local backups that changed. A long copy goes on after the answer."""
        path = f"/bucket/copy?user={user}"
        return BucketView.model_validate_json(await self._call("POST", path, wait=_BUCKET_TIMEOUT_SECONDS))

    async def old_backups(self, asked: Cleanup) -> OldBackups:
        """What this cleanup would delete in the bucket: nothing is. SecretNotFoundError: another bucket took its place."""
        answer = await self._call("POST", "/bucket/old", body=asked.model_dump_json(), wait=_BUCKET_TIMEOUT_SECONDS)
        return OldBackups.model_validate_json(answer)

    async def delete_old_backups(self, asked: Cleanup) -> CleanupView:
        """Have `secrets` delete them, after a yes only. A long cleanup goes on after the answer: ask again."""
        answer = await self._call("POST", "/bucket/cleanup", body=asked.model_dump_json(), wait=_BUCKET_TIMEOUT_SECONDS)
        return CleanupView.model_validate_json(answer)

    async def open_maps_key_field(self, user: UUID, secret_id: UUID | None = None) -> OpenedField:
        """`secret_id`: of a Google Maps key the vault lost, which comes back under it."""
        body = OpenSetup(user=user, id=secret_id).model_dump_json()
        return OpenedField.model_validate_json(await self._call("POST", "/maps-key/fields", body=body))

    async def heartbeat(self) -> HeartbeatView | None:
        """Where each sign goes and when it last arrived. None: none is set up."""
        return _HEARTBEAT.validate_json(await self._call("GET", "/heartbeat"))

    async def save_heartbeat(self, addresses: Heartbeat) -> None:
        """HeartbeatRefusedError: a test ping didn't reach one of them, so neither was saved."""
        await self._call("PUT", "/heartbeat", body=addresses.model_dump_json(), wait=_SIGN_SECONDS)

    async def say_alive(self) -> None:
        """Have `secrets` tell the heartbeat service that Jess is running, if one is set up. It knows where."""
        await self._call("POST", "/heartbeat/alive", wait=_SIGN_SECONDS)

    async def open_client_field(self, asked: OpenClient) -> OpenedField:
        """A field for the client ID and secret of a connection's app."""
        return OpenedField.model_validate_json(
            await self._call("POST", "/clients/fields", body=asked.model_dump_json())
        )

    async def start_sign_in(self, asked: StartSignIn) -> StartedSignIn:
        """The provider's address to open. SignInFailedError: the connection has no client ID and secret yet."""
        return StartedSignIn.model_validate_json(await self._call("POST", "/sign-ins", body=asked.model_dump_json()))

    async def finish_sign_in(self, brought: FinishSignIn) -> SignedInAccount:
        """Pass on what the redirect brought. The account, once `secrets` holds its sign-in."""
        body = brought.model_dump_json()
        answer = await self._call("POST", "/sign-ins/finish", body=body, wait=_SIGN_IN_SECONDS)
        return SignedInAccount.model_validate_json(answer)

    async def signed_in_account(self, user: UUID, connection: str) -> SignedInAccount:
        """The account a connection is signed in to. SecretNotFoundError: none, or its sign-in was lost."""
        path = f"/accounts?user={user}&connection={connection}"
        return SignedInAccount.model_validate_json(await self._call("GET", path))

    async def forget_account(self, user: UUID, connection: str) -> None:
        """Delete an account's sign-in and its app's client from the vault, and end any sign-in under way."""
        await self._call("DELETE", f"/accounts?user={user}&connection={connection}")

    async def recovery_kit(self) -> RecoveryKit:
        """Its version and whether it is saved: the kit itself never leaves `secrets` but to the host (D62)."""
        return RecoveryKit.model_validate_json(await self._call("GET", "/recovery-kit"))

    async def check_kit(self, check_code: str) -> RecoveryKit:
        """Mark the current version saved, if this is its code."""
        body = CheckCode(check_code=check_code).model_dump_json()
        return RecoveryKit.model_validate_json(await self._call("POST", "/recovery-kit/check", body=body))

    async def trust_passkey(self, new: NewPasskey) -> bool:
        """Report a passkey just created. Whether it may confirm going back: only one the server asked for (D76)."""
        answer = await self._call("POST", "/passkeys", body=new.model_dump_json())
        return Trusted.model_validate_json(answer).trusted

    async def ask_approval(self, asked: AskApproval) -> Question:
        return Question.model_validate_json(await self._call("POST", "/approvals", body=asked.model_dump_json()))

    async def answer_approval(self, question_id: UUID, credential: dict[str, Any]) -> None:
        """Pass the browser's answer on. Once `secrets` takes it, the host updater carries the change out."""
        body = PasskeyAnswer(credential=credential).model_dump_json()
        await self._call("POST", f"/approvals/{question_id}", body=body)

    async def _call(
        self,
        method: str,
        path: str,
        *,
        body: str | bytes | None = None,
        media_type: str = "application/json",
        wait: float = _TIMEOUT_SECONDS,
    ) -> bytes:
        headers = {"Authorization": f"Bearer {await asyncio.to_thread(self._token)}", "Content-Type": media_type}
        try:
            response = await self._client.request(method, path, content=body, headers=headers, timeout=wait)
        except httpx2.RequestError:
            raise SecretsUnavailableError from None
        if response.is_success:
            return response.content
        if (code := _code(response)) == BucketRefusedError.code:
            raise BucketRefusedError(BucketTest.model_validate(response.json()["test"]))
        if code == HeartbeatRefusedError.code:
            raise HeartbeatRefusedError(HeartbeatTest.model_validate(response.json()["test"]))
        if code == MapsKeyRefusedError.code:
            raise MapsKeyRefusedError(MapsKeyTest.model_validate(response.json()["test"]))
        if code == SignInFailedError.code:
            failed = response.json()
            raise SignInFailedError(SignInRefusal(failed["refusal"]), failed["connection"])
        if code == RUN_REVOKED:
            raise RunStoppedError
        raise self._ERRORS.get(code, SecretsUnavailableError)

    def _token(self) -> str:
        """The service credential; without it, or the service's address, there is no vault to call."""
        if self._token_file is None or not self._client.base_url.host:
            raise SecretsUnavailableError
        try:
            return self._token_file.read_text(encoding="utf-8").strip()
        except OSError:
            raise SecretsUnavailableError from None


def _code(response: httpx2.Response) -> str:
    if response.status_code == HTTPStatus.UNAUTHORIZED:
        return ""
    try:
        return str(response.json().get("error"))
    except ValueError, AttributeError:
        return ""
