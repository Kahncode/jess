"""Which audience someone is, when only a model can tell: one typed answer among the parts there are."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.brain.files import BrainUnavailableError
from jess.commands.brain.loaded import PageRead, pages_now
from jess.commands.costs.ledger import Purpose
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun
from jess.commands.scheduling.parts import NamedPerson
from jess.commands.writing.page import Part
from jess.commands.writing.picking import Closest, Place
from jess.db.brain_models import BrainPage
from jess.db.people_models import Organisation, Person
from jess.settings import get_settings

_EMAIL_LENGTH, _PAGE_LENGTH, _EMAILS_SHOWN = 500, 4_000, 3


class Whom(BaseModel):
    """Who the text is for, as Jess knows them."""

    person: NamedPerson | None = None
    pages: list[PageRead] = []


class _Which(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The number of the part. Null: they are none of these
    part: int | None


async def choose(held: HeldRun, place: Place, found: Closest, emails: list[str]) -> Part | None:
    """The part for their audience, or the closest that names none."""
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.outside.gate import Gate  # noqa: PLC0415
    from jess.outside.markers import cut  # noqa: PLC0415
    from jess.tools.loaded import loaded_in, record_sources  # noqa: PLC0415 - tools use the commands

    async with held.record.transaction() as session:
        whom = await _whom(session, place)
        name = await assistant_name(session, get_settings().data.root)
        await record_sources(session, held.id, loaded_in(whom))
    # Their name and their page may be someone else's words
    shown = (await Gate(held).answer(whom, ())).content
    known = [f"Name: {shown['person']['name']}"] if shown["person"] else []
    known += [f"What {name} knows of them:\n{cut(each['text'], _PAGE_LENGTH)}" for each in shown["pages"]]
    known += [f"The user wrote to them:\n{cut(each, _EMAIL_LENGTH)}" for each in emails[:_EMAILS_SHOWN]]
    if not known:
        # Nothing to tell by: a guess would be one audience as well as another
        return found.part
    choices = [f"{number}. {part.audience} ({part.name})" for number, part in enumerate(found.maybe, start=1)]
    told = "\n\n".join([f"Channel: {place.channel}", *known, "Audiences:\n" + "\n".join(choices)])

    def problem(said: _Which) -> str | None:
        fits = said.part is None or 1 <= said.part <= len(found.maybe)
        return None if fits else f"There is no audience {said.part}"

    user_id = held.record.user_id
    assert user_id is not None  # noqa: S101 - a run is someone's
    purpose = Purpose(Role.CLASSIFIER, item_id=held.item_id, routine=held.routine, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user_id, purpose)
    said = await structured(model, prompt("which-audience", name), told, _Which, problem)
    return found.part if said.part is None else found.maybe[said.part - 1]


async def _whom(session: AsyncSession, place: Place) -> Whom:
    """The person, with their page and their company's."""
    person, page_ids = None, list[UUID | None]()
    if place.person_id is not None:
        row = (await session.execute(select(Person).where(Person.id == place.person_id))).scalar_one()
        person = NamedPerson(id=row.id, name=row.name)
        page_ids.append(row.page_id)
    if place.company_id is not None:
        query = select(Organisation.page_id).where(Organisation.id == place.company_id)
        page_ids.append((await session.execute(query)).scalar_one())
    paths = (await session.execute(select(BrainPage.path).where(BrainPage.id.in_(page_ids)))).scalars().all()
    try:
        pages = await pages_now(session)
        return Whom(person=person, pages=[pages.read(each) for each in paths if each in pages.content])
    except BrainUnavailableError:
        return Whom(person=person)
