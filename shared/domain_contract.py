"""
What `jess` asks `secrets` about the domain of an address (tech §1.5): whether it gets mail, and since when it exists.

A domain and nothing else: no address, no name, no user.
"""

from datetime import date
from typing import Annotated

from pydantic import AfterValidator, StringConstraints

from shared.domains import in_dns
from shared.secrets_contract import Data

# Of one answer, whatever it takes: `secrets` then says what it has
LOOKUP_SECONDS = 5


def _a_domain(domain: str) -> str:
    if (name := in_dns(domain)) is None:
        msg = "Not a domain"
        raise ValueError(msg)
    return name


class AskDomain(Data):
    domain: Annotated[str, StringConstraints(max_length=320), AfterValidator(_a_domain)]


class DomainFacts(Data):
    """None: it couldn't be checked, which is never good news."""

    gets_mail: bool | None = None
    registered_on: date | None = None
