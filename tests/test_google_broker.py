"""
The broker with a Google account (tech §1.5): which requests go out, with which token, and when it is refreshed.

And signing in, as `secrets` does it: what a state is good for.
"""

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest

from jess_secrets.broker import Broker
from jess_secrets.crypto import new_key
from jess_secrets.errors import RefusedAddressError, RefusedHeaderError, WrongConnectionError
from jess_secrets.google.access import AccessTokens
from jess_secrets.google.oauth import SignInError
from jess_secrets.google.sign_ins import VALID_FOR, SignIns
from jess_secrets.vault import Vault
from shared.secrets_contract import ForwardRequest, Kind
from shared.sign_in_contract import (
    AccountRef,
    FinishSignIn,
    Provider,
    SignedInAccount,
    SignInRefusal,
    StartSignIn,
    connection_name,
)
from tests.fake_google import CALENDAR_LIST, CLIENT, FakeGoogle

USER = UUID("01900000-0000-7000-8000-000000000001")
EVENTS = "https://www.googleapis.com/calendar/v3/calendars/en.be%23holiday%40group.v.calendar.google.com/events"


@dataclass
class Bench:
    vault: Vault
    google: FakeGoogle = field(default_factory=FakeGoogle)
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
        return connection, (await self.sign_ins.start(StartSignIn(account=account))).address

    async def signed_in(self, account: str) -> SignedInAccount:
        _, address = await self.start()
        return await self.finish(self.google.consent(address, account))

    async def finish(self, brought: dict[str, str]) -> SignedInAccount:
        return await self.sign_ins.finish(FinishSignIn(state=brought["state"], code=brought["code"]))

    async def send(self, account: SignedInAccount, **change: Any) -> int:  # noqa: ANN401
        given = {
            "user": USER,
            "connection": account.connection,
            "secret_id": account.secret_id,
            "method": "GET",
            "url": CALENDAR_LIST,
        }
        return (await self.broker.forward(ForwardRequest.model_validate(given | change))).status


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(Vault.open(tmp_path / "vault.db", new_key()))


@pytest.mark.parametrize(
    "url",
    [
        f"{CALENDAR_LIST}?maxResults=250&pageToken=a%2Fb",
        f"{EVENTS}?singleEvents=true&timeMin=2026-12-01T00%3A00%3A00Z",
        "https://people.googleapis.com/v1/people/me/connections?personFields=names",
    ],
)
async def test_the_listed_reads_go_out(bench: Bench, url: str) -> None:
    account = await bench.signed_in("1001")
    bench.google.requests.clear()

    await bench.send(account, url=url)

    (sent,) = bench.google.requests
    assert str(sent.url) == url


_HOST = "https://www.googleapis.com"
_V3 = f"{_HOST}/calendar/v3"


@pytest.mark.parametrize(
    "change",
    [
        *({"method": method} for method in ("POST", "PUT", "PATCH", "DELETE", "HEAD")),
        {"method": "POST", "url": EVENTS},
        {"body": b"aGVsbG8="},
        # Google would obey it
        {"headers": {"X-HTTP-Method-Override": "DELETE"}},
        *(
            {"url": url}
            for url in (
                # Outside the allowlist
                f"{_V3}/calendars/primary",
                f"{_V3}/calendars/primary/acl",
                f"{_V3}/users/me/settings",
                f"{_HOST}/drive/v3/files",
                "https://gmail.googleapis.com/gmail/v1/users/me/messages",
                "https://oauth2.googleapis.com/token",
                "https://people.googleapis.com/calendar/v3/users/me/calendarList",
                f"{CALENDAR_LIST}?access_token=another",
                f"{CALENDAR_LIST}?alt=media",
                # Look-alikes
                "https://www.googleapis.com.evil.example/calendar/v3/users/me/calendarList",
                "https://www.googleapis.com./calendar/v3/users/me/calendarList",
                "https://www.g\u043e\u043egleapis.com/calendar/v3/users/me/calendarList",
                "https://www.googleapis.com@evil.example/calendar/v3/users/me/calendarList",
                "https://www.googleapis.com:8443/calendar/v3/users/me/calendarList",
                "http://www.googleapis.com/calendar/v3/users/me/calendarList",
                f"{CALENDAR_LIST}/",
                f"{_V3}//users/me/calendarList",
                f"{_V3}/users/me/calendarlist",
                # Encoded: read one way here, maybe another way there
                f"{_V3}/users/me/calendar%4Cist",
                f"{_V3}/users%2Fme/calendarList",
                f"{_V3}/calendars/%2e%2e/events",
                f"{_V3}/calendars/primary%2Facl%3F/events",
                f"{_V3}/calendars/a%252Fb/events",
                f"{_V3}/calendars/primary/events/%2e%2e",
                f"{_V3}/calendars/a%00/events",
                f"{_V3}/calendars/primary/../../../../drive/v3/files",
            )
        ),
    ],
)
async def test_a_write_and_any_other_address_is_refused(bench: Bench, change: dict[str, Any]) -> None:
    account = await bench.signed_in("1001")
    bench.google.requests.clear()

    with pytest.raises(RefusedAddressError):
        await bench.send(account, **change)

    assert bench.google.requests == []


async def test_another_connections_token_is_refused(bench: Bench) -> None:
    mine, other = await bench.signed_in("1001"), await bench.signed_in("1002")
    bench.google.requests.clear()

    for change in ({"secret_id": other.secret_id}, {"user": uuid.uuid7()}):
        with pytest.raises(WrongConnectionError):
            await bench.send(mine, **change)
    # The app's client secret is no token either
    client = bench.vault.find(user=USER, connection=mine.connection, kind=Kind.OAUTH_CLIENT)
    with pytest.raises(RefusedAddressError):
        await bench.send(mine, secret_id=client)
    # Nor does a token go in a header that isn't its own
    with pytest.raises(RefusedHeaderError):
        await bench.send(mine, secret_header="Accept")  # noqa: S106

    assert bench.google.requests == []


async def test_a_token_is_refreshed_before_it_ends_once_for_all_who_wait(bench: Bench) -> None:
    account = await bench.signed_in("1001")
    await bench.send(account)
    assert bench.google.refreshes == 0

    # Google would still take it for a few minutes
    bench.now += timedelta(minutes=56)
    statuses = await asyncio.gather(*(bench.send(account) for _ in range(5)))

    assert (statuses, bench.google.refreshes) == ([200] * 5, 1)


async def test_a_token_refused_before_its_time_is_replaced(bench: Bench) -> None:
    account = await bench.signed_in("1001")
    bench.google.end_access()

    assert (await bench.send(account), bench.google.refreshes) == (200, 1)


@pytest.mark.parametrize(
    ("error", "refusal"),
    [
        ("invalid_grant", SignInRefusal.ENDED),
        ("deleted_client", SignInRefusal.CLIENT_REFUSED),
        ("admin_policy_enforced", SignInRefusal.ORGANIZATION),
    ],
)
async def test_a_refused_refresh_says_why_and_deletes_nothing(bench: Bench, error: str, refusal: SignInRefusal) -> None:
    account = await bench.signed_in("1001")
    bench.now += timedelta(hours=2)
    bench.google.refresh_error = error

    with pytest.raises(SignInError) as failed:
        await bench.send(account)

    assert failed.value.refusal is refusal
    assert bench.sign_ins.account(USER, account.connection) == account


async def test_a_state_reused_expired_or_never_given_is_refused(bench: Bench) -> None:
    connection, address = await bench.start()
    brought = bench.google.consent(address, "1001")
    assert (await bench.finish(brought)).connection == connection
    _, late = await bench.start()
    too_late = bench.google.consent(late, "1002")
    bench.now += VALID_FOR
    sent = len(bench.google.requests)

    for refused in (brought, too_late, brought | {"state": "another"}):
        with pytest.raises(SignInError) as failed:
            await bench.finish(refused)
        assert failed.value.refusal is SignInRefusal.STATE_REFUSED
    # Their codes went nowhere
    assert len(bench.google.requests) == sent


async def test_of_two_sign_ins_under_way_with_one_account_the_second_is_refused(bench: Bench) -> None:
    (_, first), (second, address) = await bench.start(), await bench.start()
    await bench.finish(bench.google.consent(first, "1001"))

    with pytest.raises(SignInError) as failed:
        await bench.finish(bench.google.consent(address, "1001"))

    assert failed.value.refusal is SignInRefusal.ACCOUNT_CONNECTED
    # Its token would tie the connection to the wrong account
    assert bench.vault.find(user=USER, connection=second, kind=Kind.OAUTH_TOKEN) is None


async def test_a_code_of_another_sign_in_is_refused(bench: Bench) -> None:
    (_, first), (_, second) = await bench.start(), await bench.start()
    code = bench.google.consent(first, "1001")["code"]

    with pytest.raises(SignInError) as failed:
        await bench.finish(bench.google.consent(second, "1002") | {"code": code})

    assert failed.value.refusal is SignInRefusal.SIGN_IN_REFUSED
