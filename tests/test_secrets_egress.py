"""What `secrets` gives a run's way out, and refuses whatever `jess` asks (tech §1.4). The proxy itself: test_egress_proxy."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import httpx2
import pytest
from cryptography import x509
from pydantic import SecretStr
from sqlalchemy import select

from jess.commands.secrets.reached import record_reached
from jess.db.database import Database
from jess.db.run_models import RunReached
from jess_secrets.api import Proxy, create_app
from jess_secrets.crypto import new_key
from jess_secrets.egress.keys import CA_CERTIFICATE, CA_KEY, TOKENS_KEY, TOKENS_PUBLIC, create_keys
from jess_secrets.egress.probe import probe
from jess_secrets.vault import Vault
from shared.egress_contract import Reached, ReachResult
from shared.secrets_contract import Kind
from tests.secrets_service import TOKEN, client_of, details

CREDENTIAL = "the-proxy-s-credential"
USER = UUID("01900000-0000-7000-8000-000000000001")
HOST = "api.example.com"
POLICY = "/egress-proxy/policy"


class Service:
    def __init__(self, folder: Path) -> None:
        for name in ("proxy", "tokens", "sandbox"):
            (folder / name).mkdir()
        self.folder = folder
        self.keys = (folder / "proxy", folder / "tokens", folder / "sandbox")
        create_keys(*self.keys)
        self.vault = Vault.open(folder / "vault.db", new_key())
        proxy = Proxy(SecretStr(CREDENTIAL), folder / "tokens" / TOKENS_KEY)
        self.app = create_app(self.vault, SecretStr(TOKEN), Path("no backups folder"), proxy=proxy)

    async def call(
        self, method: str, path: str, body: object = None, *, as_: str = TOKEN, **headers: str
    ) -> httpx2.Response:
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(self.app), base_url="http://secrets") as client:
            return await client.request(method, path, json=body, headers={"Authorization": f"Bearer {as_}", **headers})

    async def may(self, token: str) -> httpx2.Response:
        return await self.call("POST", POLICY, {}, as_=CREDENTIAL, **{"X-Iron-Tenant-Token": token})

    def key(self, value: str = "sk-invented-8c1e", **about: Any) -> dict[str, str]:  # noqa: ANN401
        saved = details(**({"connection": "example", "allowed_hosts": [HOST]} | about))
        return {
            "secret_id": str(self.vault.store(user=USER, details=saved, value=value)),
            "connection": saved.connection,
        }


@pytest.fixture
def service(tmp_path: Path) -> Service:
    return Service(tmp_path)


def lease(*, token: int = 1, lasts: int = 60, run: UUID | None = None) -> dict[str, Any]:
    ends = datetime.now(UTC) + timedelta(seconds=lasts)
    return {"run": str(run or uuid7()), "token": token, "expires_at": ends.isoformat()}


def asked(**changes: object) -> dict[str, Any]:
    return {"user": str(USER), "lease": lease(), "reach": "named", "jess_tools": False, "hosts": [HOST]} | changes


async def test_jess_and_the_proxy_each_open_their_own_routes_alone(service: Service) -> None:
    given = (await service.call("POST", "/egress", asked())).json()
    as_jess = await service.call("POST", POLICY, {}, **{"X-Iron-Tenant-Token": given["token"]})
    assert (as_jess.status_code, (await service.may(given["token"])).status_code) == (401, 200)
    for method, path in (("POST", "/egress"), ("GET", "/secrets"), ("POST", "/forward"), ("GET", "/egress/reached")):
        assert (await service.call(method, path, as_=CREDENTIAL)).status_code == 401


async def test_a_browsers_way_out_takes_a_yes_once_and_widens_while_it_lasts(service: Service) -> None:
    """A page may ask for many parts, and no other run's list grows: neither one with a key, nor one that was stopped."""
    grant, claim = _yes()
    browser = asked(jess_tools=True, effect=claim)
    assert (await service.call("POST", "/egress", browser)).status_code == 403
    assert (await service.call("POST", "/egress", browser | {"effect": claim | {"grant": None}})).status_code == 403
    assert (await service.call("POST", "/grants", grant)).is_success
    given = (await service.call("POST", "/egress", browser)).json()
    assert (await service.call("POST", "/egress", browser | {"lease": lease()})).status_code == 403

    async def widen(lease: object, *hosts: str) -> int:
        return (await service.call("POST", "/egress/widen", {"lease": lease, "hosts": hosts})).status_code

    assert await widen(browser["lease"], "cdn.example.org") < 300
    assert "cdn.example.org" in (await service.may(given["token"])).text
    assert await widen(browser["lease"], *(f"{each}.example.org" for each in range(100))) in {403, 422}
    with_key = asked(keys=[service.key()])
    assert (await service.call("POST", "/egress", with_key)).is_success
    assert await widen(with_key["lease"], "cdn.example.org") == 403
    await service.call("POST", "/runs/revoke", {"run": browser["lease"]["run"], "token": 1})
    assert await widen(browser["lease"], "more.example.org") in {403, 409}


@pytest.mark.parametrize(
    "changes",
    [
        {"reach": "external", "hosts": [], "jess_tools": True},
        {"lease": lease(lasts=-1)},
    ],
)
async def test_a_way_out_a_run_may_not_have_is_refused(service: Service, changes: dict[str, Any]) -> None:
    assert (await service.call("POST", "/egress", asked(**changes))).status_code in {403, 409}


async def test_only_an_outside_service_s_key_goes_to_a_run_and_only_to_its_hosts(service: Service) -> None:
    refused = [
        service.key(connection="openrouter"),
        service.key(kind=Kind.OAUTH_CLIENT),
        service.key(allowed_hosts=["example.org"]),
        service.key(value="two\nlines-of-it"),
        # Another's
        service.key() | {"connection": "another"},
    ]
    for key in refused:
        assert (await service.call("POST", "/egress", asked(keys=[key]))).is_client_error
    # Nor beside a host that may not get it: a service can repeat a key in a redirect
    key = service.key()
    assert (await service.call("POST", "/egress", asked(keys=[key], hosts=[HOST, "example.org"]))).is_client_error
    assert (await service.call("POST", "/egress", asked(keys=[key]))).is_success


async def test_a_way_out_lasts_as_its_lease_and_a_deleted_key_ends_it(service: Service) -> None:
    key = service.key()
    of_the_run = lease(lasts=60)
    given = (await service.call("POST", "/egress", asked(lease=of_the_run, keys=[key]))).json()
    longer = lease(lasts=120, run=UUID(of_the_run["run"]))
    assert (await service.call("POST", "/egress/renew", longer)).is_success
    # Asked again, by whoever took the run over: the first token is void, and the one before can't come back
    taken_over = lease(token=2, run=UUID(of_the_run["run"]))
    newer = (await service.call("POST", "/egress", asked(lease=taken_over, keys=[key]))).json()
    assert (await service.may(given["token"])).status_code == 403
    assert (await service.call("POST", "/egress", asked(lease=longer))).is_client_error
    assert (await service.call("POST", "/egress/renew", longer)).is_client_error

    assert (await service.may(newer["token"])).status_code == 200
    assert (await service.call("DELETE", f"/secrets/{key['secret_id']}?user={USER}")).is_success
    assert (await service.may(newer["token"])).status_code == 403


def test_every_rule_the_self_check_tries_holds() -> None:
    rules = probe()
    assert rules
    assert [rule for rule, holds in rules.items() if not holds] == []


def test_the_keys_are_made_once_and_only_the_certificate_is_the_sandbox_s(service: Service) -> None:
    proxy, tokens, sandbox = service.keys
    before = {path: path.read_bytes() for folder in service.keys for path in folder.iterdir()}
    assert {path.name for path in proxy.iterdir()} == {CA_KEY, CA_CERTIFICATE, TOKENS_PUBLIC}
    assert [path.name for path in tokens.iterdir()] == [TOKENS_KEY]
    assert [path.name for path in sandbox.iterdir()] == [CA_CERTIFICATE]
    assert {(path.stat().st_mode & 0o777) for path in (proxy / CA_KEY, tokens / TOKENS_KEY)} == {0o400}

    create_keys(*service.keys)
    assert {path: path.read_bytes() for path in before} == before

    # One without the other is made again, and the sandbox trusts the new one
    (proxy / CA_KEY).unlink()
    create_keys(*service.keys)
    renewed = (sandbox / CA_CERTIFICATE).read_bytes()
    assert renewed == (proxy / CA_CERTIFICATE).read_bytes() != before[proxy / CA_CERTIFICATE]
    x509.load_pem_x509_certificate(renewed)


async def test_what_a_run_reached_is_recorded_once_then_forgotten(
    service: Service, database: Database, user_id: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = datetime(2026, 12, 27, 9, tzinfo=UTC)
    waiting = [
        Reached(
            seq=seq, id=uuid7(), user=user_id, run=uuid7(), at=at, host=HOST, method="GET", result=result, status=status
        )
        for seq, (result, status) in enumerate([(ReachResult.REACHED, 200), (ReachResult.REFUSED, 403)], start=1)
    ]
    client = client_of(service.app, service.folder)
    forgotten: list[int] = []

    async def reached(after: int) -> list[Reached]:
        return [each for each in waiting if each.seq > after]

    async def forget(up_to: int) -> None:
        forgotten.append(up_to)

    monkeypatch.setattr(client, "reached", reached)
    monkeypatch.setattr(client, "forget_reached", forget)
    for told in ([], [2]):
        async with database.transaction(user_id=user_id) as session:
            await record_reached(session, client)
        assert forgotten == told
    async with database.transaction(user_id=user_id) as session:
        kept = (await session.execute(select(RunReached).order_by(RunReached.status))).scalars().all()
    assert [(each.run_id, each.host, each.method, each.result, each.status) for each in kept] == [
        (each.run, HOST, "GET", each.result.value, each.status) for each in waiting
    ]


def _yes() -> tuple[dict[str, Any], dict[str, Any]]:
    """To one thing on a website: the grant, as Jess passes it on, and the claim of its effect."""
    same = {"action": "website.act", "target": f"https://{HOST}/", "version": None, "digest": "0" * 64}
    grant = same | {"id": str(uuid7()), "user": str(USER), "connection": "jess", "expires_at": "2999-01-01T00:00:00Z"}
    about = {"reaches_others": True, "undoable": False, "tainted": True, "answers_you": False}
    return grant, same | about | {"space": str(uuid7()), "grant": grant["id"]}
