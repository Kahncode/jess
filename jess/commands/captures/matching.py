"""
What may be the same thing, found by code from the words two titles share; a model then says which is (features §5).

Accents, case and endings don't count: "Réserver l'hôtel" and "reserve hotel" share a word.
"""

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.injection.origins import title_is_outside
from jess.commands.items.common import OPEN_STATUSES, Preset
from jess.commands.wording import key_of, plain_words
from jess.db.models import Item

# How much of a word counts: "invoices" and "invoice" are one
_STEM = 5
_SHORT = 3
# Those that share words, then the newest: a thing may be said again in other words, or another language
_MOST_ALIKE, _MOST_RECENT = 40, 40
# From how much of the shorter title both must hold to maybe be the same
_ALIKE = 0.6


@dataclass(frozen=True)
class OpenItem:
    id: UUID
    title: str
    preset: str
    parent_id: UUID | None
    space_id: UUID
    # Its words may be someone else's
    tainted: bool


def _stems(text: str) -> frozenset[str]:
    return frozenset(each[:_STEM] for each in plain_words(text) if len(each) >= _SHORT or each.isdigit())


async def open_items(session: AsyncSession, *, without: Collection[UUID] = ()) -> list[OpenItem]:
    """Everything still to do, projects too, the newest first."""
    columns = (Item.id, Item.title, Item.preset, Item.parent_id, Item.space_id, title_is_outside())
    query = select(*columns).where(Item.status.in_(OPEN_STATUSES), Item.id.not_in(without)).order_by(Item.id.desc())
    return [OpenItem(*row) for row in await session.execute(query)]


def shortlist(text: str, items: Sequence[OpenItem]) -> list[OpenItem]:
    """What a text may speak of: the items whose title shares the most words with it, and the newest."""
    said = _stems(text)
    shared = [(len(stems & said) / len(stems), each) for each in items if (stems := _stems(each.title))]
    alike = [each for share, each in sorted(shared, key=lambda pair: -pair[0]) if share > 0]
    return list(dict.fromkeys([*alike[:_MOST_ALIKE], *items[:_MOST_RECENT]]))


def alike(one: str, other: str) -> float:
    """How close two titles are: 2 for the same, 0 for two that aren't close."""
    if key_of(one) == key_of(other):
        return 2.0
    mine, theirs = _stems(one), _stems(other)
    share = len(mine & theirs) / min(len(mine), len(theirs)) if mine and theirs else 0.0
    return share if share >= _ALIKE else 0.0


def closeness(one: str, other: str) -> float:
    """To tell which of several titles is the closest: as `alike`, but the words that only one of them has count too."""
    if (close := alike(one, other)) in {0.0, 2.0}:
        return close
    mine, theirs = _stems(one), _stems(other)
    return 2 * len(mine & theirs) / (len(mine) + len(theirs))


def maybe_same(title: str, items: Iterable[OpenItem]) -> list[OpenItem]:
    """The items whose title is close to this one, exactly the same first."""
    found = [(share, each) for each in items if (share := alike(title, each.title))]
    return [each for _, each in sorted(found, key=lambda pair: -pair[0])]


async def same_title(
    session: AsyncSession, title: str, *, project_id: UUID | None = None, without: Collection[UUID] = ()
) -> UUID | None:
    """The open item by exactly that title, in that project if one is given; never a project."""
    key = key_of(title)
    for each in await open_items(session, without=without):
        here = project_id is None or each.parent_id == project_id
        if key and here and each.preset != Preset.PROJECT and key_of(each.title) == key:
            return each.id
    return None


async def project_named(session: AsyncSession, name: str) -> UUID | None:
    key = key_of(name)
    found = [each for each in await open_items(session) if each.preset == Preset.PROJECT]
    return next((each.id for each in found if key and key_of(each.title) == key), None)
