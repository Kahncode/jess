"""The broker and the sign-ins of `secrets`, with a fake Google beyond them and a clock a test moves."""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx2

from jess_secrets.broker import Broker
from jess_secrets.google.access import AccessTokens
from jess_secrets.google.sign_ins import SignIns
from jess_secrets.vault import Vault
from shared.drive_contract import DriveChoice
from shared.forward_contract import ForwardRequest, ForwardResponse
from shared.sign_in_contract import (
    AccountRef,
    FinishSignIn,
    MailChoice,
    Provider,
    SignedInAccount,
    StartSignIn,
    connection_name,
    drive_permissions,
)
from tests.fake_google import CALENDAR_LIST, CLIENT, FakeGoogle

USER = UUID("01900000-0000-7000-8000-000000000001")


@dataclass
class Bench:
    vault: Vault
    google: FakeGoogle = field(default_factory=FakeGoogle)
    # What is on for the accounts that sign in
    choice: MailChoice = field(default_factory=MailChoice)
    drive: DriveChoice = field(default_factory=DriveChoice)
    now: datetime = datetime(2026, 12, 24, 9, tzinfo=UTC)

    def __post_init__(self) -> None:
        self.http = httpx2.AsyncClient(transport=httpx2.MockTransport(self.google))
        tokens = AccessTokens(self.vault, self.http, lambda: self.now)
        self.sign_ins = SignIns(self.vault, tokens, "https://jess.test")
        self.broker = Broker(self.vault, self.http, tokens)

    async def start(self) -> tuple[str, str]:
        """A new connection with its app, and the address to sign in at."""
        connection = connection_name(Provider.GOOGLE, uuid.uuid7())
        account = AccountRef(user=USER, connection=connection, label="Google, personal account")
        self.sign_ins.save_client(account, CLIENT, None)
        asked = (*self.choice.permissions(), *drive_permissions(self.drive))
        return connection, (await self.sign_ins.start(StartSignIn(account=account, asked=asked))).address

    async def signed_in(self, account: str) -> SignedInAccount:
        _, address = await self.start()
        return await self.finish(self.google.consent(address, account))

    async def finish(self, brought: dict[str, str]) -> SignedInAccount:
        return await self.sign_ins.finish(FinishSignIn(state=brought["state"], code=brought["code"]))

    async def send(self, account: SignedInAccount, **change: Any) -> int:  # noqa: ANN401
        return (await self.ask(account, **change)).status

    async def ask(self, account: SignedInAccount, **change: Any) -> ForwardResponse:  # noqa: ANN401
        given = {
            "user": USER,
            "connection": account.connection,
            "secret_id": account.secret_id,
            "method": "GET",
            "url": CALENDAR_LIST,
        }
        return await self.broker.forward(ForwardRequest.model_validate(given | change))
