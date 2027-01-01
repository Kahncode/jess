"""`secrets` lets an effect out only by your yes to exactly that, once, or by a rule that covers it (tech §1.5)."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import httpx2
import pytest

from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from tests.secrets_service import HOST, TOKEN, details, service

USER, SPACE = UUID(int=1), UUID(int=2)
CLAIM: dict[str, Any] = {
    "action": "tests.move",
    "space": str(SPACE),
    "target": "dentist",
    "version": "1",
    "digest": "0" * 64,
    "recipients": ["marta@example.com"],
    "reaches_others": True,
    "undoable": True,
    "tainted": False,
    "answers_you": False,
}
ALONE = {"recipients": [], "reaches_others": False, "answers_you": True}


class Bench:
    def __init__(self, client: httpx2.AsyncClient, secret_id: UUID, reached: list[httpx2.Request]) -> None:
        self.client, self.secret_id, self.reached = client, secret_id, reached
        self.grant_id = str(uuid7())

    async def send(self, **claim: Any) -> int:  # noqa: ANN401
        in_run = claim.pop("in_run", True)
        run = {"run": str(UUID(int=3)), "token": 1, "expires_at": "2999-01-01T00:00:00Z"}
        request = {
            "user": str(USER),
            "connection": "openrouter",
            "secret_id": str(self.secret_id),
            "run": run if in_run else None,
            "effect": CLAIM | claim,
            "method": "POST",
            "url": f"https://{HOST}/move",
        }
        answer = await self.client.post("/forward", json=request)
        if answer.status_code != httpx2.codes.OK:
            assert answer.json() == {"error": "effect_not_allowed"}
        return answer.status_code

    async def say_yes(self, **change: Any) -> None:  # noqa: ANN401
        same = {key: CLAIM[key] for key in ("action", "target", "version", "digest")}
        grant = {"id": self.grant_id, "user": str(USER), "connection": "openrouter", **same}
        kept = await self.client.post("/grants", json=grant | {"expires_at": "2999-01-01T00:00:00Z"} | change)
        assert kept.status_code == httpx2.codes.NO_CONTENT

    async def allow(self, recipient: str | None, level: str) -> None:
        rule = {"connection": "openrouter", "action": "tests.move", "space": str(SPACE)}
        rules = [rule | {"recipient": recipient, "level": level}]
        await self.client.put("/trust-rules", json={"user": str(USER), "rules": rules})


@pytest.fixture
async def bench(tmp_path: Path) -> AsyncIterator[Bench]:
    vault, reached = Vault.open(tmp_path / "vault.db", new_key()), []

    def outside(request: httpx2.Request) -> httpx2.Response:
        reached.append(request)
        return httpx2.Response(200)

    secret_id = vault.store(user=USER, details=details(), value="sk-1")
    headers = {"Authorization": f"Bearer {TOKEN}"}
    transport = httpx2.ASGITransport(service(vault, outside))
    async with httpx2.AsyncClient(transport=transport, base_url="http://secrets:8082", headers=headers) as client:
        yield Bench(client, secret_id, reached)


async def test_a_yes_lets_its_effect_out_once(bench: Bench) -> None:
    await bench.say_yes()
    assert await bench.send(grant=bench.grant_id) == httpx2.codes.OK

    # The same yes passed on again doesn't bring it back
    await bench.say_yes()
    assert await bench.send(grant=bench.grant_id) == httpx2.codes.FORBIDDEN
    assert len(bench.reached) == 1


async def test_a_yes_to_several_uses_lets_each_out_once_and_no_other(bench: Bench) -> None:
    first, second, other = ({"name": "archive", "arguments": each * 64} for each in "abc")
    await bench.say_yes(uses=[first, second])

    async def use(tool: dict[str, str] | None, **more: str) -> bool:
        return await bench.send(grant=bench.grant_id, tool=tool, **more) == httpx2.codes.OK

    assert [await use(each) for each in (other, None, first, first)] == [False, False, True, False]
    assert not await use(second, digest="1" * 64)
    # Passed on again, it brings back none
    await bench.say_yes(uses=[first, second])
    assert [await use(each) for each in (first, second, second)] == [False, True, False]
    assert len(bench.reached) == 2


@pytest.mark.parametrize(
    "other", [{"action": "tests.rename"}, {"target": "lunch"}, {"version": "2"}, {"digest": "1" * 64}]
)
async def test_a_yes_is_for_that_effect_alone(bench: Bench, other: dict[str, str]) -> None:
    await bench.say_yes()

    assert await bench.send(grant=bench.grant_id, **other) == httpx2.codes.FORBIDDEN
    assert bench.reached == []


async def test_a_yes_that_expired_or_was_never_given_lets_nothing_out(bench: Bench) -> None:
    assert await bench.send(grant=bench.grant_id) == httpx2.codes.FORBIDDEN
    await bench.say_yes(expires_at="2026-01-01T00:00:00Z")
    assert await bench.send(grant=bench.grant_id) == httpx2.codes.FORBIDDEN


@pytest.mark.parametrize(
    ("rule", "claim", "passes"),
    [
        (None, {}, False),
        ((None, "ask"), {}, False),
        ((None, "tell"), {}, True),
        ((None, "tell"), {"space": str(UUID(int=9))}, False),
        ((None, "silent"), {"tainted": True}, False),
        (("marta@example.com", "tell"), {"tainted": True}, True),
        (("anna@example.com", "tell"), {}, False),
        # Yours alone, and undoable: only for a run that answers you
        (None, ALONE, True),
        (None, ALONE | {"in_run": False}, False),
        (None, ALONE | {"undoable": False}, False),
        ((None, "ask"), ALONE, False),
    ],
)
async def test_without_a_yes_a_rule_must_cover_it(
    bench: Bench,
    rule: tuple[str | None, str] | None,
    claim: dict[str, Any],
    passes: bool,  # noqa: FBT001
) -> None:
    if rule:
        await bench.allow(*rule)

    assert await bench.send(**claim) == (httpx2.codes.OK if passes else httpx2.codes.FORBIDDEN)
    assert len(bench.reached) == passes
