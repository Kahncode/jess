"""
Jess's own search (tech §5.4, D181): several public engines at once, without a key, by a library in the sandbox.

One function, `ask_engines`, so that the library can be replaced: nothing else names it, nor an engine.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from jess.commands.runs.leases import HeldRun
from jess.web.outing import go_out
from shared.home_contract import Route

# By the library's own names, each with the only host it is asked at
ENGINES = {
    "brave": "search.brave.com",
    "duckduckgo": "html.duckduckgo.com",
    "mojeek": "www.mojeek.com",
    "startpage": "www.startpage.com",
    "yahoo": "search.yahoo.com",
}
_MOST_RESULTS = 10
# How long one may take to answer
_SECONDS = {Route.DIRECT: 15, Route.HOME: 8}


class Found(BaseModel):
    """One result, as an engine gave it."""

    address: str = Field(max_length=5_000)
    title: str
    text: str


_ANSWERS = TypeAdapter(dict[str, list[Found] | None])


@dataclass(frozen=True)
class Answers:
    # None: none of them answered
    results: list[Found] | None
    refused: frozenset[str]
    answered: frozenset[str]


async def ask_engines(held: HeldRun, query: str, names: Collection[str], route: Route) -> Answers:
    """`names`: those to ask, of `ENGINES`. One that gave nothing while another found something refused too."""
    asked = sorted(names)
    arguments = [query, str(_SECONDS[route]), *asked]
    ended = await go_out(held, "search", arguments, [ENGINES[each] for each in asked], route)
    try:
        said = _ANSWERS.validate_json(ended.out) if ended else {}
    except ValidationError:
        said = {}
    answered = frozenset(name for name in asked if said.get(name) is not None)
    found = frozenset(name for name in answered if said[name])
    # Some send a page without results instead of a refusal
    answered = found or answered
    lists = {name: said[name] or [] for name in sorted(answered)}
    return Answers(_merged(lists) if answered else None, frozenset(asked) - answered, answered)


def _merged(lists: Mapping[str, list[Found]]) -> list[Found]:
    """What most engines found first, then by the best place any gave it."""
    first: dict[str, Found] = {}
    places: dict[str, list[int]] = {}
    for found in lists.values():
        for place, each in enumerate(found):
            first.setdefault(each.address, each)
            places.setdefault(each.address, []).append(place)
    order = sorted(first, key=lambda address: (-len(places[address]), min(places[address])))
    return [first[address] for address in order[:_MOST_RESULTS]]
