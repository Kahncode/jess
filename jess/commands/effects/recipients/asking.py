"""
What is asked about an address you never confirmed (tech §1.5, §4.4): its domain, of `secrets`, and whether it fits, of a model.

Outside any transaction, each with a limit on its time: what doesn't answer couldn't be checked, which is said and is
never good news. `secrets` gets a domain alone. The model gets the name, the company, its domain and the address, and its
answer can only add a finding.
"""

import asyncio
import hashlib
import json
from collections.abc import Sequence
from datetime import date, timedelta
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from pydantic_ai.models import Model

from jess.commands.effects.actions import FrozenData
from jess.commands.effects.judging import SETTINGS, classifier, in_time
from jess.commands.effects.recipients.domains import domain_of
from jess.commands.effects.recipients.findings import CheckedAddress, Found, Said
from jess.commands.effects.recipients.known import Met
from jess.commands.secrets.client import SecretsClient
from jess.jobs import Work
from jess.outside.markers import marked, new_mark
from shared.domain_contract import LOOKUP_SECONDS, DomainFacts
from shared.domains import in_dns
from shared.effect_contract import Address

_SECONDS = 20
_DOMAIN_SECONDS = LOOKUP_SECONDS + 1
# Beyond, the others couldn't be checked
_MOST, _AT_ONCE = 20, 8
_NEW = timedelta(days=30)


class Unconfirmed(FrozenData):
    address: Address
    name: str | None
    company: str | None
    company_domain: str | None

    @property
    def shown(self) -> str:
        """For the model. An address or a name may hold someone else's words."""
        mark = new_mark()
        said = {"Name": self.name, "Company": self.company, "The company's domain": self.company_domain}
        lines = [f"{label}: {marked(value, mark) if value else 'not known'}" for label, value in said.items()]
        return "\n".join([*lines, f"Address: {marked(self.address, mark)}"])


class AddressQuestion(FrozenData):
    asked: tuple[Unconfirmed, ...]
    space_id: UUID
    run_id: UUID | None

    @property
    def digest(self) -> str:
        return hashlib.sha256(json.dumps([each.model_dump() for each in self.asked]).encode()).hexdigest()


class AddressAnswer(FrozenData):
    """`about`: the digest of the question it answers."""

    about: str
    said: dict[Address, Said]


class Fit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name_fits: bool
    company_fits: bool


def question_about(met: Sequence[Met], space_id: UUID, run_id: UUID | None) -> AddressQuestion | None:
    """None: you know them all."""
    asked = tuple(
        Unconfirmed(
            address=each.checked.address,
            name=each.name,
            company=each.checked.company,
            company_domain=each.checked.company_domain,
        )
        for each in met
        if each.unknown
    )
    return AddressQuestion(asked=asked, space_id=space_id, run_id=run_id) if asked else None


async def ask_about(work: Work, client: SecretsClient, question: AddressQuestion) -> AddressAnswer:
    asked, turns = question.asked[:_MOST], asyncio.Semaphore(_AT_ONCE)
    domains = sorted({name for each in asked if (name := in_dns(domain_of(each.address)))})

    async def fit(each: Unconfirmed) -> Fit | None:
        if not each.name and not each.company:
            return None
        async with turns:
            return await _ask(work, client, question, each)

    found, fits = await asyncio.gather(
        asyncio.gather(*(in_time(client.domain(each), _DOMAIN_SECONDS, "The check of a domain") for each in domains)),
        asyncio.gather(*(in_time(fit(each), _SECONDS, "The check of an address") for each in asked)),
    )
    by_domain = {domain: each or DomainFacts() for domain, each in zip(domains, found, strict=True)}
    said = {}
    for each, fitting in zip(asked, fits, strict=True):
        about = by_domain.get(in_dns(domain_of(each.address)) or "", DomainFacts())
        said[each.address] = Said(
            gets_mail=about.gets_mail,
            registered_on=about.registered_on,
            name_fits=fitting.name_fits if fitting and each.name else None,
            company_fits=fitting.company_fits if fitting and each.company else None,
        )
    return AddressAnswer(about=question.digest, said=said)


async def _ask(work: Work, client: SecretsClient, question: AddressQuestion, each: Unconfirmed) -> Fit:
    model, name = await classifier(work, client, question.space_id, question.run_id)
    return await fit_of(model, name, each)


async def fit_of(model: Model, assistant: str, each: Unconfirmed) -> Fit:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415

    return await structured(model, prompt("fits", assistant), each.shown, Fit, settings=SETTINGS)


def checked_with(
    met: Sequence[Met], question: AddressQuestion | None, answer: AddressAnswer | None, today: date
) -> tuple[CheckedAddress, ...]:
    """
    All there is to say of the recipients. What was found before is all kept: an answer only adds to it.

    One on another question than this one says nothing.
    """
    said = answer.said if question and answer and answer.about == question.digest else {}
    checked = (
        _add(each, said.get(each.checked.address, Said()), today) if each.unknown else each.checked for each in met
    )
    return tuple(each for each in checked if each.found)


def _add(met: Met, said: Said, today: date) -> CheckedAddress:
    checked = met.checked
    adds = {
        Found.NO_MAIL: said.gets_mail is False,
        Found.NEW_DOMAIN: said.registered_on is not None and today - said.registered_on <= _NEW,
        Found.WRONG_NAME: said.name_fits is False,
        Found.WRONG_COMPANY: said.company_fits is False,
        Found.MAIL_UNKNOWN: said.gets_mail is None,
        Found.AGE_UNKNOWN: said.registered_on is None,
        Found.FIT_UNKNOWN: bool(met.name or checked.company) and said.name_fits is None and said.company_fits is None,
    }
    found = *checked.found, *(each for each, is_so in adds.items() if is_so)
    return checked.model_copy(update={"found": found, "said": said})
