"""What `secrets` says of `home-exit` in the tests, and the web and the tailnet as they answer from home."""

from dataclasses import dataclass, field
from ipaddress import IPv4Address

import pytest

from jess.commands.home_route.state import turn_on
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import InvalidValueError, SecretsUnavailableError
from jess.jobs import Work
from shared.home_contract import HomeComputer, HomeExit
from tests.egress_stand_in import Asked

COMPUTER = HomeComputer(address=IPv4Address("100.64.0.7"), name="study")
# Jess's own in the tailnet, and the page that shows who asks
SERVER, SEEN_AT = IPv4Address("100.64.0.2"), "http://seen.example/"
HOME_ADDRESS, SERVER_ADDRESS = "203.0.113.7", "198.51.100.4"


@dataclass
class FakeHomeExit:
    says: HomeExit = field(default_factory=lambda: HomeExit(running=True, joined=True, computers=[COMPUTER]))
    awake: bool = True
    # `secrets` doesn't answer
    down: bool = False
    asked: int = 0

    async def read(self) -> HomeExit:
        self.asked += 1
        if self.down:
            raise SecretsUnavailableError
        return self.says.model_copy(update={"on": self.awake and self.says.chosen is not None})

    async def choose(self, address: IPv4Address) -> None:
        if address not in {each.address for each in self.says.computers}:
            raise InvalidValueError
        self.says = self.says.model_copy(update={"chosen": address})

    async def remove(self) -> None:
        self.says = HomeExit()

    async def turned_on(self, work: Work) -> None:
        """As its test left it."""
        await self.choose(COMPUTER.address)
        async with work.transaction() as session:
            await turn_on(session, COMPUTER, HOME_ADDRESS, SERVER_ADDRESS)


def fake_home_exit(monkeypatch: pytest.MonkeyPatch) -> FakeHomeExit:
    home = FakeHomeExit()
    monkeypatch.setattr(SecretsClient, "home_exit", lambda _: home.read())
    monkeypatch.setattr(SecretsClient, "choose_home_computer", lambda _, address: home.choose(address))
    monkeypatch.setattr(SecretsClient, "remove_home_exit", lambda _: home.remove())
    return home


@dataclass
class Beyond:
    """What answers beyond one of the two proxies: a page that shows who asks, and your tailnet when a rule is too wide."""

    address: str
    wide: bool = False

    def __call__(self, asked: Asked) -> tuple[int, str, bytes]:
        if asked.host == "seen.example":
            return 200, "text/plain", f"fl=1\nip={self.address}\nts=2\n".encode()
        # HTTPS's own server, asked in clear
        return (400, "text/plain", b"HTTP request to an HTTPS server") if self.wide else (502, "text/plain", b"")
