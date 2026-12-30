"""The files of `deploy/egress/` as they run outside their containers, for `egress_bench`."""

import re
import shlex
from dataclasses import dataclass
from ipaddress import IPv4Network
from pathlib import Path

from tests.egress_outside import PUBLIC

SHIPPED = Path(__file__).parents[1] / "deploy" / "egress"


@dataclass(frozen=True)
class Changes:
    """What differs from the containers, in the text of the shipped files."""

    secrets: str
    names: str
    answers_last: str | None
    # The address in the place of `home-exit`'s
    door: str | None
    by_home: bool

    def config(self, keys: Path) -> str:
        text = (SHIPPED / "config.yaml").read_text(encoding="utf-8")
        if self.answers_last:
            text, replaced = re.subn(r'(fresh_for|stale_for): "\w+"', rf'\1: "{self.answers_last}"', text)
            assert replaced == 2
        text = text.replace("/run/jess/egress-keys", str(keys)).replace("http://secrets:8082", self.secrets)
        # Loopback stays denied, but for the address that stands for the public ones. That of `home-exit` has its own line
        left = [IPv4Network("127.0.0.0/8")]
        for each in filter(None, (PUBLIC, self.door)):
            left = [part for net in left for part in _without(net, IPv4Network(f"{each}/32"))]
        [loopback] = [line for line in text.splitlines() if '"127.0.0.0/8"' in line]
        text = text.replace(loopback, "\n".join(f'    - "{each}"' for each in left))
        assert '"192.0.2.0/24"' in text
        return text.replace("192.0.2.0/24", f"{self.door}/32") if self.door else text

    def start(self, folder: Path) -> str:
        text = (SHIPPED / "start.sh").read_text(encoding="utf-8").replace("http://secrets:8082", self.secrets)
        text = text.replace("/tmp/egress-home.yaml", shlex.quote(str(folder / "egress-home.yaml")))  # noqa: S108
        if self.door:
            network = r"192\.0\.2\.0\/24"
            assert network in text
            text = text.replace(network, self.door.replace(".", r"\.") + r"\/32").replace("192.0.2.3", self.door)
        return text


def _without(network: IPv4Network, address: IPv4Network) -> list[IPv4Network]:
    return list(network.address_exclude(address)) if address.subnet_of(network) else [network]
