"""An email made for the tests, and whom you know when it is sent: for the check of recipients."""

from pathlib import Path
from typing import Any

from sqlalchemy import select

from jess.commands.brain.pages import CreatePage
from jess.commands.brain.paths import PageKind
from jess.commands.decisions.templates import ApprovePayload
from jess.commands.decisions.views import DecisionView
from jess.commands.effects.actions import Answering, Declared, Recipient, TargetState, register_effect
from jess.commands.effects.approving import asked_of
from jess.commands.effects.recipients.findings import Found
from jess.commands.people.addresses import AddAddress, NewAddress
from jess.commands.people.companies import SetCompany
from jess.commands.people.persons import AddPerson
from jess.commands.people.views import Channel
from jess.db.people_models import Organisation
from jess.jobs import Work
from tests.effect_desk import EffectDesk, MoveThing, effect_desk
from tests.fake_openrouter import Reply, calls
from tests.items import run

ANNA, FAKE_ANNA = "anna@bakery.example", "anna@bakerry.example"
PAUL, OLGA, LENA = "paul.berg@contoso.example", "olga@contoso.example", "lena.holm@fabrikam.example"
SENT = "tests.send"


@register_effect
class SendThing(MoveThing):
    """An email about a thing, to one person: it can go to another address of theirs."""

    action = SENT
    does_for = "email"
    yes_label = "Send it"
    no_label = "Don't send"
    goes_to = "This email goes to"
    address: str = ANNA
    name: str | None = None
    # Who wrote what it answers, at another address than the one it asks to answer to
    sender: str | None = None

    def declare(self, target: TargetState | None) -> Declared:
        answering = Answering(sender=self.sender, reply_to=self.address) if self.sender else None
        changes = {"recipients": (Recipient(address=self.address, name=self.name),), "answering": answering}
        return super().declare(target).model_copy(update=changes | {"reaches_others": True, "undoable": False})

    def readdressed(self, old: str, new: str) -> SendThing | None:
        return self.model_copy(update={"address": new}) if old == self.address else None

    def facts(self, target: TargetState | None) -> list[Any]:
        fact = super().facts(target)[0]
        return [fact.model_copy(update={"label": "To", "value": self.address})]


def fits(*, name: bool = True, company: bool = True) -> Reply:
    return calls("final_result", name_fits=name, company_fits=company)


async def recipient_desk(work: Work, folder: Path) -> EffectDesk:
    """You know Anna; and Contoso by Olga, where Paul is, whose address you don't have. Every domain gets mail."""
    desk = await effect_desk(work, folder)
    desk.domains.registered = {}
    desk.model.answer = fits()
    async with desk.work.transaction() as session:
        await run(session, CreatePage(kind=PageKind.COMPANY, name="Contoso", text="A client."))
    async with desk.work.transaction() as session:
        contoso = (await session.execute(select(Organisation.id))).scalar_one()
        for name, address in (("Anna", ANNA), ("Olga", OLGA), ("Paul Berg", None)):
            person = (await run(session, AddPerson(name=name))).id
            if address is not None:
                await run(session, AddAddress(person_id=person, new=email(address)))
            if name != "Anna":
                await run(session, SetCompany(person_id=person, company_id=contoso))
    return desk


def email(address: str) -> NewAddress:
    return NewAddress(channel=Channel.EMAIL, address=address)


def sent(desk: EffectDesk, address: str, name: str | None = None, **given: Any) -> SendThing:  # noqa: ANN401
    return SendThing(space_id=desk.space_id, secret_id=desk.secret_id, address=address, name=name, **given)


async def found_on(desk: EffectDesk, card: DecisionView) -> set[Found]:
    async with desk.work.transaction() as session:
        return {each for one in (await asked_of(session, card.id)).checked for each in one.found}


def approval(card: DecisionView) -> ApprovePayload:
    assert isinstance(card.payload, ApprovePayload)
    return card.payload
