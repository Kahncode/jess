"""
Going out from home (tech §5.5): what `jess` and `secrets` say to each other of `home-exit`, the Tailscale container.

No network joins it to either: `secrets` hands it a key and a choice, and reads what it says, in a folder in memory that
these two alone mount. The key is given through a secure field, handed over, and kept nowhere.
"""

from enum import StrEnum
from ipaddress import IPv4Address
from uuid import UUID

from pydantic import Field

from shared.secrets_contract import Data


class Route(StrEnum):
    """Where a page or a search of the sandbox goes out from. `jess_sandbox` has the proxy of each."""

    DIRECT = "direct"
    HOME = "home"


class JoinProblem(StrEnum):
    """Why `home-exit` isn't in your tailnet, once it was given a key."""

    # Used already, expired, or not a key
    KEY_REFUSED = "key_refused"
    # A key without the tag would give it all that your own devices may reach: it left at once
    KEY_UNTAGGED = "key_untagged"
    # The host couldn't start `home-exit`, or nothing took the key in time: it was deleted, unused
    NOT_STARTED = "not_started"


class HomeComputer(Data):
    """A device of your tailnet that offers to be an exit node, and is allowed to."""

    # Its address in the tailnet
    address: IPv4Address
    name: str = Field(max_length=253)


class HomeExit(Data):
    """What `home-exit` said last. It is read from a folder, so nothing here waits for it."""

    # It runs, and said something within the last minute
    running: bool = False
    # A key was given that it hasn't used yet: the host starts it, which downloads its image the first time
    joining: bool = False
    joined: bool = False
    problem: JoinProblem | None = None
    computers: list[HomeComputer] = Field(default_factory=list)
    chosen: IPv4Address | None = None
    # The chosen computer answered its last try, a few seconds ago. Never Tailscale's own word, which stays "online" after
    # a computer went to sleep
    on: bool = False
    # Jess's own address in the tailnet, when `home-exit` sees this server at all: your rule should hide it
    server: IPv4Address | None = None


class ChooseComputer(Data):
    address: IPv4Address


class OpenHomeKey(Data):
    user: UUID
