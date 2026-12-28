"""What a run of the weekly tidying reads of one group of pages, and the typed answer code checks (tech §4.2)."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated

from pydantic import BaseModel, ConfigDict, Field

from jess.commands.brain.known import Fact, one_line
from jess.commands.brain.loaded import Pages
from jess.commands.decisions.beside import FoundIn
from jess.commands.injection.checked import Verdict
from jess.commands.tidying.looking import DeadLink, Look
from jess.outside.markers import cut

if TYPE_CHECKING:
    # `jess.ai` and the agents use the commands
    from jess.outside.gate import Gate

_PAGE_LENGTH = 12_000


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SamePages(_Part):
    page: int
    other: int


class MeantLink(_Part):
    link: int
    page: int


class Disagreeing(_Part):
    fact: int
    other: int


class Tidied(_Part):
    same: Annotated[list[SamePages], Field(max_length=10)] = []
    links: Annotated[list[MeantLink], Field(max_length=50)] = []
    disagree: Annotated[list[Disagreeing], Field(max_length=20)] = []


@dataclass(frozen=True)
class Given:
    """What the model was given. Its answer names each by its number, from 1."""

    text: str
    pages: Sequence[str]
    facts: Sequence[tuple[str, Fact]]
    links: Sequence[DeadLink]

    def problem(self, found: Tidied) -> str | None:
        pages, facts, links = (range(1, len(each) + 1) for each in (self.pages, self.facts, self.links))
        numbered = [(n, pages, "page") for pair in found.same for n in (pair.page, pair.other)]
        numbered += [(n, facts, "fact") for pair in found.disagree for n in (pair.fact, pair.other)]
        numbered += [(each.link, links, "link") for each in found.links]
        numbered += [(each.page, pages, "page") for each in found.links]
        wrong = [f"there is no {kind} {number}" for number, there, kind in numbered if number not in there]
        if not wrong:
            same = {frozenset((pair.page, pair.other)) for pair in found.same}
            wrong += [
                f"facts {pair.fact} and {pair.other} are on two pages that you don't say are the same"
                for pair in found.disagree
                if len(on := {self.pages.index(self.facts[n - 1][0]) + 1 for n in (pair.fact, pair.other)}) > 1
                and on not in same
            ]
        return "; ".join(wrong[:10]) or None


async def give(gate: Gate, look: Look, pages: Pages, paths: Sequence[str]) -> Given:
    """
    Each page with its facts numbered, and the links to nothing that may mean one of them.

    A link that may mean a page that isn't here isn't given: the model couldn't know that there is another.
    """
    from jess.outside.pages import tell_page  # noqa: PLC0415 - it uses the gate, which uses the commands

    facts: list[tuple[str, Fact]] = []
    said: list[str] = []
    for number, path in enumerate(paths, start=1):

        def label(fact: Fact, path: str = path) -> str:
            facts.append((path, fact))
            return f"[F{len(facts)}] "

        told = await tell_page(gate, pages, path, label)
        said.append(f"Page {number}, {told.path}:\n{cut(told.text, _PAGE_LENGTH)}")
    links = [each for each in look.dead if {each.page, *each.near} <= set(paths)]
    names = await _names(gate, pages, links)
    named = [(link, name) for link, name in zip(links, names, strict=True) if name is not None]
    for number, (link, name) in enumerate(named, start=1):
        said.append(f"Link {number}, on page {paths.index(link.page) + 1}, leads nowhere: {name}")
    return Given("\n\n".join(said), paths, facts, [link for link, _ in named])


async def _names(gate: Gate, pages: Pages, links: Sequence[DeadLink]) -> list[str | None]:
    """As the model reads each: marked on a page that holds someone else's words. None: held back, or not checked."""
    outside = {each.page for each in links if pages.loaded(each.page).untrusted}
    things = {
        FoundIn(place="page", name=page): [one_line(each.link) for each in links if each.page == page]
        for page in outside
    }
    verdicts = await gate.verdicts(things)

    def told(each: DeadLink) -> str | None:
        if each.page not in outside:
            return one_line(each.link)
        verdict = verdicts[FoundIn(place="page", name=each.page)]
        return gate.say(one_line(each.link), verdict) if verdict is Verdict.CLEAR else None

    return [told(each) for each in links]
