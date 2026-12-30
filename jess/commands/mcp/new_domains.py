"""Which domains are too new to be trusted by their name alone (tech §5.2, D151), as `secrets` finds out."""

from collections.abc import Iterable
from datetime import date, timedelta

from pydantic import BaseModel, ConfigDict, ValidationError

from jess.commands.layer import CommandError
from jess.commands.secrets.client import SecretsClient
from shared.domains import registrable

# As for an address you never wrote to (D151)
_NEW = timedelta(days=30)


class NewDomain(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    domain: str
    registered_on: date


async def ages_of(
    client: SecretsClient, hosts: Iterable[str], today: date
) -> tuple[tuple[NewDomain, ...], tuple[str, ...]]:
    """
    Of the domains these hosts are part of: those registered in the last 30 days, and those that couldn't be checked.

    A new one may imitate a service: its card says so. What can't be checked isn't said fine.
    """
    new, unknown = list[NewDomain](), list[str]()
    for domain in sorted({each for host in hosts if (each := registrable(host.partition(":")[0]))}):
        try:
            since = (await client.domain(domain)).registered_on
        except CommandError, ValidationError:
            since = None
        if since is None:
            unknown.append(domain)
        elif today - since <= _NEW:
            new.append(NewDomain(domain=domain, registered_on=since))
    return tuple(new), tuple(unknown)
