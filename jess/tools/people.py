"""
The tools on people (features §16c, D140): who someone is, who a task is with, hours and contacts.

A model names people as the user did, and code finds who that is. What someone else claims of a person, an address or
hours, is never told as known: a run only learns that hours wait to be confirmed.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from jess.commands.decisions.raising import RaiseApproval
from jess.commands.items.common import ItemView, get_item
from jess.commands.people.answering import ContactChannel, Direction, read_history
from jess.commands.people.in_touch import EveryDays, SetRhythm
from jess.commands.people.items import ItemPeople, SetItemPeople, people_of
from jess.commands.people.naming import NotLinked, by_name, everyone, linked
from jess.commands.people.views import InTouch, NamedCompany, PersonHours, list_people
from jess.commands.proposals.people import PersonHoursWanted, propose_person_hours
from jess.commands.scheduling.parts import NamedPerson
from jess.outside.sources import Whose, declare
from jess.tools.asking import Asked, asked
from jess.tools.registry import CHAT_ONLY, Call, Result, tool

# The newest of them
_CONTACTS_TOLD = 10

PersonName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class AddedThing(ItemView):
    """The item, who it was linked to, and the names it was given that are nobody's: unknown, or several people's."""

    people: list[NamedPerson]
    not_linked: list[NotLinked]


class PeopleWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Everyone without it
    name: PersonName | None = None


class FoundPerson(NamedPerson):
    company: NamedCompany | None
    # Null: nobody said, so they limit nothing
    hours: PersonHours | None
    # Someone else says when: it waits for the user, on their page
    hours_to_confirm: bool
    # The latest email or meeting Jess knows of
    last_contact: datetime | None
    # Null: the user chose no rhythm for them
    keep_in_touch: InTouch | None


class PeopleFound(BaseModel):
    people: list[FoundPerson]


class HistoryWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    person_id: UUID


class ContactFound(BaseModel):
    channel: ContactChannel
    # From the user's side: `sent` is what they wrote
    direction: Direction
    at: datetime


class HistoryFound(BaseModel):
    """The newest contacts first, and the middle one of their last answers' times. Null: too few to say."""

    last_contact: datetime | None
    usually_answers_in_min: int | None
    contacts: list[ContactFound]


class RhythmWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    person_id: UUID
    # Null: no longer
    every_days: EveryDays | None


class RhythmSet(BaseModel):
    keep_in_touch: InTouch | None


class ItemPeopleWanted(BaseModel):
    """Those the item is with from now on: by their names as the user said them, or by their ids."""

    model_config = ConfigDict(extra="forbid")
    item_id: UUID
    people: Annotated[tuple[PersonName, ...], Field(max_length=20)] = ()
    person_ids: Annotated[tuple[UUID, ...], Field(max_length=20)] = ()
    # It can't be done unless all of them are there, or answer. Left out: as it is
    reach_people: bool | None = None


class ItemPeopleSet(ItemPeople):
    """With `not_linked`, nothing changed: ask who each is."""

    item_id: UUID
    not_linked: list[NotLinked]


declare(AddedThing, Whose.ITEM, "state")
declare(NotLinked, Whose.YOURS)
for _named in (NamedCompany, FoundPerson):
    declare(_named, Whose.NAME)
declare(PersonHours, Whose.YOURS, "time_zone")


@tool(
    "people_find",
    "Find the people the user knows, by name: their ids, their company, when they can be reached, when the user was"
    " last in touch with them, and how often they want to be.",
    PeopleWanted,
    answers=PeopleFound,
)
async def find(call: Call, wanted: PeopleWanted) -> Result:
    async with call.transaction() as session:
        ids = None
        if wanted.name is not None:
            ids = [each.id for each in by_name(wanted.name, await everyone(session))]
        people = await list_people(session, ids)
    found = [
        FoundPerson(
            id=each.id,
            name=each.name,
            company=each.company,
            hours=each.hours,
            hours_to_confirm=each.claimed_hours is not None,
            last_contact=each.last_contact,
            keep_in_touch=each.keep_in_touch,
        )
        for each in people
    ]
    return Result(f"Found {len(found)}", PeopleFound(people=found))


@tool(
    "people_history",
    "When the user was in touch with a person, by email or at a meeting, and how long that person usually takes to"
    " answer an email.",
    HistoryWanted,
    answers=HistoryFound,
)
async def history(call: Call, wanted: HistoryWanted) -> Result:
    async with call.transaction() as session:
        found = await read_history(session, wanted.person_id, limit=_CONTACTS_TOLD)
    contacts = [ContactFound.model_validate(each, from_attributes=True) for each in found.contacts]
    told = HistoryFound(
        last_contact=found.last_contact, usually_answers_in_min=found.usually_answers_in_min, contacts=contacts
    )
    return Result(f"Found {len(contacts)}", told)


@tool(
    "people_keep_in_touch",
    "Set how often the user wants to be in touch with a person, when they say so: a follow-up comes after that many days"
    " without an email or a meeting.",
    RhythmWanted,
    given_to=CHAT_ONLY,
    answers=RhythmSet,
    commands=(SetRhythm,),
)
async def keep_in_touch(call: Call, wanted: RhythmWanted) -> Result:
    done = await call.execute(SetRhythm(person_id=wanted.person_id, every_days=wanted.every_days))
    return Result(done.summary or "Nothing to change", RhythmSet(keep_in_touch=done.value.keep_in_touch))


@tool(
    "items_set_people",
    "Set who an item is with, in place of those it is with now, and whether it needs to reach them. When a name is"
    " nobody's, or several people's, nothing changes and you get it in not_linked.",
    ItemPeopleWanted,
    answers=ItemPeopleSet,
    commands=(SetItemPeople,),
)
async def set_people(call: Call, wanted: ItemPeopleWanted) -> Result:
    async with call.transaction() as session:
        named, not_linked = linked(wanted.people, await everyone(session))
        if not_linked:
            item = await get_item(session, wanted.item_id)
            now = {"people": await people_of(session, item.id), "reach_people": item.reach_people}
            return Result("Nobody by that name", ItemPeopleSet(item_id=item.id, not_linked=not_linked, **now))
    person_ids = (*wanted.person_ids, *named)
    done = await call.execute(
        SetItemPeople(item_id=wanted.item_id, person_ids=person_ids, reach_people=wanted.reach_people)
    )
    return Result(
        done.summary or "Nothing to change", ItemPeopleSet(item_id=wanted.item_id, not_linked=[], **dict(done.value))
    )


@tool(
    "people_propose_hours",
    "Ask the user, with a card, to set when a person can be reached, in that person's own time zone and in place of the"
    " hours there are. Nothing changes until they tap yes.",
    PersonHoursWanted,
    given_to=CHAT_ONLY,
    answers=Asked,
    commands=(RaiseApproval,),
)
async def propose_hours(call: Call, wanted: PersonHoursWanted) -> Result:
    async with call.transaction() as session:
        return asked(await propose_person_hours(session, wanted))
