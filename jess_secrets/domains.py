"""
What is publicly known of a domain (tech §1.5, D151): whether DNS lists a mail server for it, and when it was registered.

DNS is asked over HTTPS, and the registration data at the registry IANA names for the domain's ending. Only the part
someone registered is ever asked for: a name under it would tell its owner whatever a run put there. So whether a name
under it gets mail isn't known. What was found is remembered for a day, in memory; what failed is asked again.
"""

import asyncio
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx2
from fastapi import FastAPI

from shared.core.logging import get_logger
from shared.domain_contract import LOOKUP_SECONDS, AskDomain, DomainFacts
from shared.domains import registrable

DNS_HOST, REGISTRIES_HOST = "dns.google", "data.iana.org"
_DNS = f"https://{DNS_HOST}/resolve"
_REGISTRIES = f"https://{REGISTRIES_HOST}/rdap/dns.json"
_MAIL_SERVER = 15
_NO_ERROR, _NO_SUCH_DOMAIN = 0, 3
_MAX_BYTES = 1024 * 1024
_REMEMBERED = timedelta(days=1)
_MOST = 2000


class UnreadableError(Exception):
    """The answer doesn't say."""


class Domains:
    def __init__(
        self,
        client: httpx2.AsyncClient,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        seconds: float = LOOKUP_SECONDS,
    ) -> None:
        self._client, self._clock, self._seconds = client, clock, seconds
        self._memory: dict[tuple[str, str], tuple[datetime, Any]] = {}

    async def facts(self, domain: str) -> DomainFacts:
        """None for what fails, or takes too long: neither waits for the other."""
        if (name := registrable(domain)) is None:
            return DomainFacts()
        gets_mail, registered_on = await asyncio.gather(
            self._in_time("mail", name, self._gets_mail) if name == domain else _unknown(),
            self._in_time("age", name, self._registered_on),
        )
        return DomainFacts(gets_mail=gets_mail, registered_on=registered_on)

    async def _in_time[T](self, what: str, name: str, ask: Callable[[str], Awaitable[T]]) -> T | None:
        try:
            async with asyncio.timeout(self._seconds):
                return await self._remembered(what, name, ask)
        except (httpx2.HTTPError, httpx2.InvalidURL, TimeoutError, UnreadableError, ValueError) as error:
            get_logger().info("A domain couldn't be checked", what=what, error=type(error).__name__)
            return None

    async def _remembered[T](self, what: str, name: str, ask: Callable[[str], Awaitable[T]]) -> T:
        now, key = self._clock(), (what, name)
        if (kept := self._memory.get(key)) is not None and now - kept[0] < _REMEMBERED:
            return kept[1]
        found = await ask(name)
        self._memory.pop(key, None)
        while len(self._memory) >= _MOST:
            del self._memory[next(iter(self._memory))]
        self._memory[key] = now, found
        return found

    async def _gets_mail(self, name: str) -> bool:
        answer = await self._read(_DNS, {"name": name, "type": "MX"})
        status = answer.get("Status")
        if status == _NO_SUCH_DOMAIN:
            return False
        if status != _NO_ERROR:
            raise UnreadableError
        servers = [
            each["data"].split()[-1]
            for each in _dicts(answer.get("Answer"))
            if each.get("type") == _MAIL_SERVER and isinstance(each.get("data"), str) and each["data"].strip()
        ]
        # A lone dot says that it takes no mail (RFC 7505)
        return any(each != "." for each in servers)

    async def _registered_on(self, name: str) -> date:
        registries = await self._remembered("registries", "", self._read_registries)
        if (registry := registries.get(name.rpartition(".")[2])) is None:
            raise UnreadableError
        answer = await self._read(f"{registry}domain/{name}", {})
        for each in _dicts(answer.get("events")):
            if each.get("eventAction") == "registration" and isinstance(each.get("eventDate"), str):
                return datetime.fromisoformat(each["eventDate"]).date()
        raise UnreadableError

    async def _read_registries(self, _: str) -> dict[str, str]:
        """The address of each ending's registry, over HTTPS only."""
        found: dict[str, str] = {}
        services = (await self._read(_REGISTRIES, {})).get("services")
        for each in services if isinstance(services, list) else []:
            endings, addresses = each
            secure = next((one for one in addresses if one.startswith("https://")), None)
            if secure is not None:
                found |= dict.fromkeys(endings, secure if secure.endswith("/") else f"{secure}/")
        return found

    async def _read(self, url: str, asked: dict[str, str]) -> dict[str, Any]:
        content = bytearray()
        headers = {"Accept": "application/json, application/rdap+json"}
        async with self._client.stream("GET", url, params=asked, headers=headers) as response:
            if response.status_code != httpx2.codes.OK:
                raise UnreadableError
            async for chunk in response.aiter_bytes():
                content += chunk
                if len(content) > _MAX_BYTES:
                    raise UnreadableError
        answer = json.loads(content)
        if not isinstance(answer, dict):
            raise UnreadableError
        return answer


async def _unknown() -> None:
    return None


def _dicts(value: object) -> list[dict[str, Any]]:
    return [each for each in value if isinstance(each, dict)] if isinstance(value, list) else []


def add_domains(app: FastAPI, domains: Domains) -> None:
    @app.post("/domains")
    async def facts(body: AskDomain) -> DomainFacts:
        """Whether it gets mail, and since when it is registered. No secret is used."""
        return await domains.facts(body.domain)
