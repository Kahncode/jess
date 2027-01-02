"""
One thing done on a website, as an effect (tech §1.5, §5.5; features §18b): your yes to its card, each time.

Code can't tell whom a site passes things on to, so it reaches someone and can't be undone. The card says the site, the
exact thing, and every value and file it gives: the run that does it has these and nothing else.
"""

from typing import Annotated, ClassVar, override
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import Field, StringConstraints

from jess.commands.decisions.templates import Fact, PlainText
from jess.commands.effects.actions import OWN, Declared, Doing, Effect, TargetState, register_effect
from jess.commands.effects.emails import FrozenData
from jess.commands.effects.limits import Limit
from shared.secrets_contract import Host
from shared.sign_in_contract import Provider

_LONGEST_FACT, _MOST_FACTS, _TITLE = 160, 9, 120
type Text = Annotated[str, StringConstraints(min_length=1, max_length=10_000)]


class Filled(FrozenData):
    """A value for a field of the site, by what the field is."""

    name: PlainText
    value: Text


class Given(FrozenData):
    """A file of the task's, as it was when you approved it."""

    name: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    digest: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class DoOnWebsite(Effect):
    action = "website.act"
    provider: ClassVar[Provider | None] = None
    limit = Limit.EACH_TIME
    does = "do things on websites"
    happened = "It went through"
    did_not = "It didn't"
    yes_label = "Do it"
    no_label = "Don't"
    space_id: UUID
    # Where it starts, as `jess.web.addresses.checked` has it, and the site as the proxy names it
    address: Annotated[str, StringConstraints(max_length=2_000)]
    site: Host
    what: PlainText
    values: Annotated[tuple[Filled, ...], Field(max_length=30)] = ()
    files: Annotated[tuple[Given, ...], Field(max_length=10)] = ()
    # Other sites it may open and send to, such as the one that takes the site's forms
    also: Annotated[tuple[Host, ...], Field(max_length=5)] = ()

    @property
    def sites(self) -> tuple[str, ...]:
        return (self.site, *self.also)

    @override
    def declare(self, target: TargetState | None) -> Declared:
        return Declared(
            connection=OWN,
            space_id=self.space_id,
            # The page, whatever words the run has for what it does there
            target=self.address[:1024],
            text="\n\n".join([self.what, *(each.value for each in self.values)]),
            reaches_others=True,
            undoable=False,
        )

    @override
    def title(self) -> str:
        on = f" on {urlsplit(self.address).hostname}"
        return f"{self.what[: _TITLE - len(on)]}{on}" if len(on) < _TITLE else self.what[:_TITLE]

    @override
    async def page(self, session: object) -> str:
        return self.address

    @override
    def facts(self, target: TargetState | None) -> list[Fact]:
        shown = [Fact(label=each.name, value=each.value) for each in self._on_one_line()]
        return [*self._about(), *shown]

    def _about(self) -> list[Fact]:
        facts = [Fact(label="Site", value=self.site), Fact(label="What", value=self.what)]
        facts += [Fact(label="Also sends to", value=each) for each in self.also]
        files = ", ".join(each.name for each in self.files)
        return facts + ([Fact(label="Files", value=files)] if 0 < len(files) <= _LONGEST_FACT else [])

    def _on_one_line(self) -> list[Filled]:
        return [each for each in self.values if _fits(each.value)][:_MOST_FACTS]

    @override
    def quoted(self, target: TargetState | None) -> str | None:
        """Every value and file no fact shows, and the page it starts from."""
        shown = self._on_one_line()
        rest = [f"{each.name}:\n{each.value}" for each in self.values if each not in shown]
        names = [each.name for each in self.files]
        if len(", ".join(names)) > _LONGEST_FACT:
            rest.append("Files:\n" + "\n".join(names))
        return "\n\n".join([f"Starts at:\n{self.address}", *rest])

    @override
    def for_checker(self, target: TargetState | None) -> list[Fact]:
        facts = [Fact(label="Site", value=each) for each in self.sites]
        said = f"{len(self.values)} values and {len(self.files)} files, shown to the user"
        return [*facts, Fact(label="Gives it", value=said)]

    @override
    async def perform(self, doing: Doing) -> None:
        from jess.agents.website_doer import do_on_website  # noqa: PLC0415 - the agents use the commands

        await do_on_website(doing, self)


register_effect(DoOnWebsite)


def _fits(value: str) -> bool:
    """On one line of a card, as it is: nothing trimmed, nothing hidden."""
    return value.isprintable() and value == value.strip() and len(value) <= _LONGEST_FACT
