"""
What a run in the sandbox may reach, as `jess` asks for it and `secrets` keeps it (tech §1.4).

`jess` says it when the run starts (`StartEgress`) and gets the run's token for the proxy, with a placeholder for each key.
`secrets` answers the proxy from what it kept, and says what each run reached (`Reached`) until `jess` recorded it.
"""

from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from shared.domains import registrable
from shared.effect_contract import Claim
from shared.forward_contract import RunLease
from shared.secrets_contract import Connection, Data, Host

# The `error` codes: this run may not have that way out, and the server's keys for the proxy aren't there
EGRESS_NOT_ALLOWED = "egress_not_allowed"
EGRESS_UNAVAILABLE = "egress_unavailable"
REACHED_PAGE = 500


class Reach(StrEnum):
    NONE = "none"
    # Only the hosts listed for the run
    NAMED = "named"
    # Any public address, for a run with no key and none of Jess's tools
    EXTERNAL = "external"


class RunKey(Data):
    """A key of the vault the run may use without seeing it, at the run's hosts: the key's own list must allow each."""

    secret_id: UUID
    connection: Connection


class StartEgress(Data):
    user: UUID
    lease: RunLease
    reach: Reach
    # The run has any of Jess's tools, which never go with `external`
    jess_tools: bool
    hosts: list[Host] = Field(default_factory=list, max_length=100)
    keys: list[RunKey] = Field(default_factory=list, max_length=20)
    # The effect it is opened for, as a browser's: `secrets` gives it for what you allowed alone, and once
    effect: Claim | None = None
    # With an effect alone, domains someone registered: each with all the hosts under it, at the web's two ports. A
    # redirect to one of them can't be asked about first
    domains: list[Host] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def _only_named_has_hosts(self) -> Self:
        if (self.reach is Reach.NAMED) != bool(self.hosts) or (self.keys and self.reach is not Reach.NAMED):
            msg = "hosts go with `named` and nothing else, and keys with hosts"
            raise ValueError(msg)
        if self.domains and (self.reach is not Reach.NAMED or self.keys or self.effect is None):
            msg = "domains go with an effect and named hosts, and never with keys"
            raise ValueError(msg)
        if any(registrable(each, private=True) != each for each in self.domains):
            msg = "a domain is one that someone registered"
            raise ValueError(msg)
        return self


class WidenEgress(Data):
    """More hosts for a run that has some and no key: what the pages of its site need."""

    lease: RunLease
    hosts: list[Host] = Field(min_length=1, max_length=100)


class Egress(Data):
    """What the run is given. Neither opens anything but through the proxy, nor once the run ended."""

    # `Proxy-Authorization: Bearer <token>`
    token: str = Field(repr=False)
    # By the secret's id
    placeholders: dict[UUID, str] = Field(repr=False)


class ReachResult(StrEnum):
    REACHED = "reached"
    # Its policy doesn't allow it
    REFUSED = "refused"
    # Allowed, and no answer came: no such host, or an address no run may reach
    FAILED = "failed"


class Reached(Data):
    """One request of a run, in order (`seq`): never its path, nor anything it held."""

    seq: int
    id: UUID
    user: UUID
    run: UUID
    at: AwareDatetime
    host: str
    method: str
    result: ReachResult
    status: int
