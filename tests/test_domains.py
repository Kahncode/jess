"""What `secrets` finds of a domain: with a limit on its time, a day's memory, and never more than what was registered."""

import asyncio
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

import httpx2
import pytest

from jess_secrets.domains import DNS_HOST, Domains
from shared.domain_contract import DomainFacts
from shared.domains import registrable
from tests.fake_domains import OLD, FakeDomains

NOW = datetime(2027, 1, 4, 9, tzinfo=UTC)


def domains(outside: Callable[..., object], clock: Callable[[], datetime] = lambda: NOW, seconds: float = 5) -> Domains:
    transport = httpx2.MockTransport(outside)  # pyright: ignore[reportArgumentType]
    return Domains(httpx2.AsyncClient(transport=transport), clock, seconds)


@pytest.mark.parametrize(
    ("domain", "owned", "privately"),
    [
        ("mail.contoso.co.uk", "contoso.co.uk", "contoso.co.uk"),
        ("a.b.ck", "a.b.ck", "a.b.ck"),
        ("shop.www.ck", "www.ck", "www.ck"),
        ("anna.github.io", "github.io", "anna.github.io"),
        ("почта.пекарня.рф", "xn--80ajpngj0i.xn--p1ai", "xn--80ajpngj0i.xn--p1ai"),
        ("co.uk", None, None),
        ("[192.0.2.1]", None, None),
        ("192.0.2.1", None, None),
    ],
)
def test_the_part_someone_registered(domain: str, owned: str | None, privately: str | None) -> None:
    assert (registrable(domain), registrable(domain, private=True)) == (owned, privately)


async def test_a_domain_is_remembered_for_a_day_and_a_failure_is_not() -> None:
    now, fake = [NOW], FakeDomains(without_mail={"empty.example"})
    asking = domains(fake, lambda: now[0])
    assert await asking.facts("contoso.example") == DomainFacts()

    fake.registered = {"contoso.example": date(2026, 12, 30)}
    found = DomainFacts(gets_mail=True, registered_on=date(2026, 12, 30))
    assert await asking.facts("contoso.example") == found
    asked = len(fake.asked)
    now[0] += timedelta(hours=23)
    assert (await asking.facts("contoso.example"), len(fake.asked)) == (found, asked)
    now[0] += timedelta(hours=2)
    fake.registered = {}
    assert await asking.facts("contoso.example") == DomainFacts(gets_mail=True, registered_on=OLD)
    # Whether a name under it gets mail isn't known, and it is never asked for
    assert await asking.facts("mail.contoso.example") == DomainFacts(registered_on=OLD)
    assert (await asking.facts("empty.example")).gets_mail is False
    # Its registry answers without HTTPS alone
    assert (await asking.facts("contoso.test")).registered_on is None
    assert fake.names == {"contoso.example", "empty.example", "contoso.test"}


async def test_a_slow_answer_is_given_up_and_holds_up_nothing_else() -> None:
    fake, never = FakeDomains(registered={}), asyncio.Event()

    async def outside(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == DNS_HOST:
            await never.wait()
        return fake(request)

    async with asyncio.timeout(5):
        found = await domains(outside, seconds=0.2).facts("contoso.example")

    assert found == DomainFacts(gets_mail=None, registered_on=OLD)


@pytest.mark.parametrize(
    ("answer", "gets_mail"),
    [
        ({"Status": 3}, False),
        ({"Status": 0}, False),
        ({"Status": 0, "Answer": [{"type": 15, "data": "0 ."}]}, False),
        ({"Status": 2}, None),
        (["not", "an", "answer"], None),
    ],
    ids=["no such domain", "no server", "takes no mail", "DNS failed", "unreadable"],
)
async def test_what_dns_says_of_its_mail(answer: object, gets_mail: bool | None) -> None:  # noqa: FBT001
    found = await domains(lambda _: httpx2.Response(200, json=answer)).facts("contoso.example")
    assert found.gets_mail is gets_mail
