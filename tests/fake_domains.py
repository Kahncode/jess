"""DNS over HTTPS, IANA's list of registries and one registry, for the domains a test invents."""

from dataclasses import dataclass, field
from datetime import date

import httpx2

from jess_secrets.domains import DNS_HOST, REGISTRIES_HOST

REGISTRY = "registry.example"
OLD = date(2015, 3, 1)


@dataclass
class FakeDomains:
    # None: nobody answers, as in a test that isn't about them
    registered: dict[str, date] | None = None
    without_mail: set[str] = field(default_factory=set)
    asked: list[httpx2.Request] = field(default_factory=list)

    def answers_for(self, request: httpx2.Request) -> bool:
        return request.url.host in {DNS_HOST, REGISTRIES_HOST, REGISTRY}

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.asked.append(request)
        if self.registered is None:
            return httpx2.Response(503)
        if request.url.host == DNS_HOST:
            servers = (
                [] if request.url.params["name"] in self.without_mail else [{"type": 15, "data": "10 mx.example."}]
            )
            return httpx2.Response(200, json={"Status": 0, "Answer": servers})
        if request.url.host == REGISTRIES_HOST:
            # The first can't be asked: it has no HTTPS
            services = [[["test"], ["http://registry.test/"]], [["example", "com"], [f"https://{REGISTRY}/"]]]
            return httpx2.Response(200, json={"services": services})
        day = self.registered.get(request.url.path.removeprefix("/domain/"), OLD)
        events = [{"eventAction": "last changed", "eventDate": "2026-12-01T00:00:00Z"}]
        events.append({"eventAction": "registration", "eventDate": f"{day}T04:00:00Z"})
        return httpx2.Response(200, json={"events": events})

    @property
    def names(self) -> set[str]:
        """The domains asked for, however they were."""
        dns = {each.url.params["name"] for each in self.asked if each.url.host == DNS_HOST}
        return dns | {each.url.path.removeprefix("/domain/") for each in self.asked if each.url.host == REGISTRY}
