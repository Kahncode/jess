"""What a source is matched to (tech §2.9): a list code builds, of the open items it may speak of, projects and people."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.captures.interpreting import Known, Named
from jess.commands.captures.knowing import as_named, refs
from jess.commands.captures.matching import OpenItem, open_items, shortlist
from jess.commands.decisions.beside import FoundIn
from jess.commands.injection.origins import outside_people
from jess.commands.items.common import Preset
from jess.commands.people.naming import everyone
from jess.commands.people.views import Channel
from jess.commands.settings import read_settings
from jess.commands.wording import key_of
from jess.db.people_models import ContactAddress

if TYPE_CHECKING:
    # `jess.ai` and the agents use the commands
    from jess.outside.gate import Gate

_MOST_PROJECTS, _MOST_PEOPLE = 200, 60


@dataclass(frozen=True)
class Beside:
    known: Known
    people: dict[str, Named]
    # The nearest project each task is in
    project_of: dict[UUID, UUID]

    @property
    def items(self) -> set[UUID]:
        return {each.id for each in (*self.known.projects.values(), *self.known.items.values())}

    async def told(self, gate: Gate) -> str:
        """Those whose name is someone else's words are checked and marked."""
        known = self.known
        titles = {each.id: each.name for each in (*known.projects.values(), *known.items.values()) if each.outside}
        shown = dict(await gate.titles(titles))
        theirs = [each for each in self.people.values() if each.outside]
        places = {each.id: FoundIn(place="contact", id=each.id, name=each.name) for each in theirs}
        verdicts = await gate.verdicts({places[each.id]: [each.name] for each in theirs})
        shown |= {each.id: gate.say(each.name, verdicts[places[each.id]]) for each in theirs}
        return there_told(known, self.people, shown)


def there_told(known: Known, people: Mapping[str, Named], shown: Mapping[UUID, str]) -> str:
    """`shown`: the names that aren't given as they are."""
    lists = (("Tasks there are", known.items), ("Projects", known.projects), ("People", people))
    return "\n\n".join(_listed(name, there, shown) for name, there in lists)


def _listed(name: str, there: Mapping[str, Named], shown: Mapping[UUID, str]) -> str:
    lines = [f"- {ref}: {shown.get(each.id, each.name)}" for ref, each in there.items()]
    return f"{name}:\n" + ("\n".join(lines) or "None")


async def known_beside(session: AsyncSession, text: str) -> Beside:
    everything = await open_items(session)
    projects = [each for each in everything if each.preset == Preset.PROJECT][:_MOST_PROJECTS]
    tasks = shortlist(text, [each for each in everything if each.preset != Preset.PROJECT])
    known = Known(projects=refs("P", as_named(projects)), items=refs("I", as_named(tasks)))
    return Beside(known, refs("H", await _people(session, text)), _projects(everything))


def _projects(items: Collection[OpenItem]) -> dict[UUID, UUID]:
    by_id, found = {each.id: each for each in items}, {}
    for item in items:
        above = item
        while above is not None and above.preset != Preset.PROJECT:
            above = by_id.get(above.parent_id) if above.parent_id else None
        if above is not None:
            found[item.id] = above.id
    return found


async def _people(session: AsyncSession, text: str) -> list[Named]:
    """Those whose name, first name or address is in it."""
    words, lower = f" {key_of(text)} ", text.lower()
    address = select(ContactAddress.person_id, func.lower(ContactAddress.address)).where(
        ContactAddress.channel == Channel.EMAIL, ContactAddress.person_id.is_not(None)
    )
    written = {person_id for person_id, each in await session.execute(address) if each in lower}
    outside = await outside_people(session)
    return [
        Named(each.id, " ".join(each.name.split()), outside=each.id in outside)
        for each in await everyone(session)
        if each.id in written or any(f" {name} " in words for name in _names(each.name))
    ][:_MOST_PEOPLE]


def _names(name: str) -> Collection[str]:
    parts = key_of(name).split()
    return {" ".join(parts), parts[0]} if parts else set()


async def about_now(session: AsyncSession, now: datetime) -> str:
    settings, zone = await read_settings(session), await zone_or_utc(session)
    today = now.astimezone(zone).date()
    language = f" The user's language: {settings.locale}." if settings.locale else ""
    return f"Today is {today:%A} {today.isoformat()}, {zone.key}.{language}"
