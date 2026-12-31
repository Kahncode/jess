"""
Jess's calls to the `secrets` container (tech §1.2), with its service credential.

A value only passes through `save`, from the page to `secrets`: it is never parsed, logged, hashed or stored here.
"""

import copy
from collections.abc import Callable
from typing import Any, Self
from uuid import UUID

import httpx2
from pydantic import AwareDatetime, TypeAdapter

from jess.commands.secrets.calling import Sent
from jess.commands.secrets.egress import EgressCalls
from jess.commands.secrets.home import HomeCalls
from jess.commands.secrets.mcp import McpCalls
from jess.commands.secrets.push import PushCalls
from jess.commands.secrets.streaming import OpenedStream
from jess.settings import SecretsSettings
from shared.approval_contract import Approve
from shared.calendar_contract import UseCalendar
from shared.domain_contract import LOOKUP_SECONDS, AskDomain, DomainFacts
from shared.drive_contract import KeepDrive
from shared.effect_contract import Claim, Grant, TrustRules
from shared.forward_contract import ForwardRequest, ForwardResponse, RevokeRun, RunLease
from shared.heartbeat_contract import Heartbeat, HeartbeatView
from shared.mail_contract import SendProbe
from shared.mcp_contract import MCP_STREAM_PATH, McpRequest
from shared.secrets_contract import (
    VALUE_MEDIA_TYPE,
    BucketView,
    CheckCode,
    Cleanup,
    CleanupView,
    Held,
    OldBackups,
    OpenedField,
    OpenField,
    OpenReplacement,
    OpenSetup,
    RecoveryKit,
    Saved,
    SecretDetails,
    SecretEvent,
)
from shared.sign_in_contract import (
    FinishSignIn,
    OpenClient,
    SignedInAccount,
    StartedSignIn,
    StartSignIn,
)
from shared.stream_contract import STREAM_PATH
from shared.tool_use import ToolUse

# `secrets` answers these once the bucket did, or after a minute without an answer from it
_BUCKET_TIMEOUT_SECONDS = 75
# Longer than a sign waits for the heartbeat service
_SIGN_SECONDS = 20
# Longer than `secrets` waits for a provider to exchange a code
_SIGN_IN_SECONDS = 30
# Longer than the broker waits for the service, after refreshing a sign-in
_FORWARD_SECONDS = 90
# Longer than a server's tool may take to begin its answer, after renewing a sign-in
_TOOL_SECONDS = 150
_READS = frozenset({"GET", "HEAD"})
_HELD: TypeAdapter[list[Held]] = TypeAdapter(list[Held])
_HEARTBEAT: TypeAdapter[HeartbeatView | None] = TypeAdapter(HeartbeatView | None)
_EVENTS: TypeAdapter[list[SecretEvent]] = TypeAdapter(list[SecretEvent])


class SecretsClient(EgressCalls, HomeCalls, McpCalls, PushCalls):
    def __init__(self, settings: SecretsSettings, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        """`transport`: tests give the service itself."""
        super().__init__(settings, transport)
        self._lease: Callable[[], RunLease] | None = None
        self._effect: Claim | None = None
        self._sent = Sent()

    def for_run(self, lease: Callable[[], RunLease]) -> Self:
        """The same client for a run: each request it has sent names the run's lease as it is then, which `secrets` checks."""
        mine = copy.copy(self)
        mine._lease = lease  # noqa: SLF001 - a copy of this one
        return mine

    def outside_run(self) -> Self:
        mine = copy.copy(self)
        mine._lease = None  # noqa: SLF001
        return mine

    def for_effect(self, effect: Claim | None, sent: Sent) -> Self:
        """The same client for one effect: each write names it, `secrets` checks what allows it, and `sent` knows of it."""
        mine = copy.copy(self)
        mine._effect, mine._sent = effect, sent  # noqa: SLF001
        return mine

    def for_use(self, use: ToolUse) -> Self:
        """The same, for one of the uses of a tool that its effect is made of (`Grant.uses`)."""
        assert self._effect is not None  # noqa: S101 - it is one effect's
        return self.for_effect(self._effect.model_copy(update={"tool": use}), self._sent)

    def without_effect(self) -> Self:
        """The same client for what an effect leaves to do that needs no yes of its own."""
        return self.for_effect(None, Sent())

    async def keep_grant(self, grant: Grant) -> None:
        """Pass your yes on. Never for a run, which can't make one."""
        self.not_for_runs()
        await self._call("POST", "/grants", body=grant.model_dump_json())

    async def keep_rules(self, rules: TrustRules) -> None:
        """Pass your trust rules on, all of them. Never for a run."""
        self.not_for_runs()
        await self._call("PUT", "/trust-rules", body=rules.model_dump_json())

    @property
    def in_run(self) -> bool:
        return self._lease is not None

    @property
    def acting(self) -> bool:
        """It is one effect's (`for_effect`)."""
        return self._effect is not None

    async def revoke_run(self, run: RevokeRun) -> None:
        """Have `secrets` refuse whatever this run still asks for with this token, or an older one."""
        await self._call("POST", "/runs/revoke", body=run.model_dump_json())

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
        leased = self._leased(request)
        sent = self._sent if leased.effect else Sent()
        with sent.trying():
            answer = await self._call("POST", "/forward", body=leased.model_dump_json(), wait=_FORWARD_SECONDS)
        return ForwardResponse.model_validate_json(answer)

    async def stream(self, request: ForwardRequest) -> OpenedStream:
        """The same, with the answer as it arrives (`_open`)."""
        return await self._open(STREAM_PATH, self._leased(request).model_dump_json(), _FORWARD_SECONDS)

    async def stream_mcp(self, request: McpRequest, *, acts: bool) -> OpenedStream:
        """
        One request of the MCP client (tech §5.2). `acts`: it calls an action, so it names the effect it is.

        ServerRefusedError: the server takes neither the key nor the sign-in any more.
        """
        says: dict[str, Any] = {} if self._lease is None else {"run": self._lease()}
        sent = self._sent if acts else Sent()
        body = request.model_copy(update=says | ({"effect": self._effect} if acts else {})).model_dump_json()
        with sent.trying():
            return await self._open(MCP_STREAM_PATH, body, _TOOL_SECONDS)

    def _leased(self, request: ForwardRequest) -> ForwardRequest:
        says: dict[str, Any] = {} if self._lease is None else {"run": self._lease()}
        if self._effect is not None and request.method not in _READS:
            says["effect"] = self._effect
        return request.model_copy(update=says)

    async def domain(self, domain: str) -> DomainFacts:
        """What is publicly known of a domain. Never pass an address: a domain is all that may leave."""
        asked = AskDomain(domain=domain).model_dump_json()
        return DomainFacts.model_validate_json(
            await self._call("POST", "/domains", body=asked, wait=LOOKUP_SECONDS + 1)
        )

    async def use_calendar(self, asked: UseCalendar) -> None:
        """Pass your yes on: this calendar is the Jess calendar. AddressNotAllowedError: it can't be."""
        await self._call("POST", "/jess-calendar", body=asked.model_dump_json(), wait=_FORWARD_SECONDS)

    async def keep_drive(self, asked: KeepDrive) -> None:
        """What you let Jess see in an account's Drive: `secrets` refuses the rest from now on."""
        await self._call("PUT", "/drive-choice", body=asked.model_dump_json())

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

    async def copy_to_bucket(self, user: UUID, saved_to: str | None = None) -> BucketView:
        """
        Have `secrets` copy the local backups that changed. A long copy goes on after the answer.

        `saved_to`: the last file of the database's changes known to be whole, however new.
        """
        path = f"/bucket/copy?user={user}" + (f"&saved_to={saved_to}" if saved_to else "")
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

    async def probe_sending(self, user: UUID, connection: str) -> SendProbe:
        """Whether the account's token could send mail (tech §1.5). Nothing is sent. SecretNotFoundError: no sign-in."""
        path = f"/accounts/send-probe?user={user}&connection={connection}"
        return SendProbe.model_validate_json(await self._call("POST", path, wait=_FORWARD_SECONDS))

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

    async def approve(self, approved: Approve) -> None:
        """Have `secrets` write the approval a passkey gave. The host updater then carries the change out."""
        await self._call("POST", "/approvals", body=approved.model_dump_json())
