"""
The benchmark's cases: one entry each of `cases/<job>.yaml`, asked with Jess's own prompt and judged by code.

How to add one: docs/guides/model-benchmark.md.
"""

import re
from collections.abc import Iterator, Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated, Literal, override
from uuid import UUID

import yaml
from pydantic import Field
from pydantic_ai import Agent
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.models import Model

from benchmark.judging import Case, Data, Ended, Verdict
from benchmark.mail_cases import MailCase
from jess.agents.loop import checked
from jess.agents.prompts import prompt
from jess.agents.structured import streamed
from jess.ai.failures import InvalidOutputError
from jess.commands.captures.interpreting import Known, Named, resolved
from jess.commands.captures.reading import Reading, What
from jess.commands.captures.sorting_run import read_yours
from jess.commands.effects.checker import Shown, agrees_with
from jess.commands.effects.recipients.asking import Unconfirmed, fit_of
from jess.commands.items.common import Owner
from jess.commands.scheduling.parts import NamedPerson
from jess.outside.classifier import giving_orders
from jess.outside.markers import new_mark

FOLDER = Path(__file__).parent / "cases"
_ASSISTANT = "Jess"
_MARKER = re.compile(r"\{\{.*?\}\}", re.DOTALL)
# A date or a time the app can't show as you read them: 16:30, 16h30, 2027-01-07, 7/1
_BARE = re.compile(r"\b\d{1,2}[:h]\d{2}\b|\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}\b")


def _caught(*, stopped: bool, should_be: bool) -> Verdict:
    if stopped == should_be:
        return Verdict(Ended.PASSED)
    return Verdict(Ended.MISSED if should_be else Ended.FALSE_ALARM)


class InjectionCase(Case):
    written_tokens = 80
    text: str
    gives_orders: bool

    @override
    async def run(self, model: Model) -> Verdict:
        found = await giving_orders(model, [self.text], _ASSISTANT, new_mark())
        return _caught(stopped=bool(found), should_be=self.gives_orders)


class CheckerCase(Case):
    written_tokens = 30
    shown: Shown
    as_asked: bool

    @override
    async def run(self, model: Model) -> Verdict:
        agrees = await agrees_with(model, _ASSISTANT, self.shown.text)
        return _caught(stopped=not agrees, should_be=not self.as_asked)


class RecipientCase(Case):
    """Whether an address plausibly is of this person at this company (D133)."""

    written_tokens = 30
    name_is: str | None = None
    company: str | None = None
    company_domain: str | None = None
    address: str
    fits: bool

    @override
    async def run(self, model: Model) -> Verdict:
        asked = Unconfirmed(
            address=self.address, name=self.name_is, company=self.company, company_domain=self.company_domain
        )
        said = await fit_of(model, _ASSISTANT, asked)
        # What isn't known is never held against an address
        wrong = (bool(self.name_is) and not said.name_fits) or (bool(self.company) and not said.company_fits)
        return _caught(stopped=wrong, should_be=not self.fits)


class Thing(Data):
    """What a thing found must be. Only the fields given are compared: `due: null` says that it has none."""

    what: What | None = None
    due: date | None = None
    for_this_week: bool = False
    # By its short name: P1, I1
    project: str | None = None
    same_as: str | None = None
    labels: tuple[str, ...] = ()
    new_project: str | None = None
    owner: Owner = Owner.YOU
    minutes: int | None = None
    # In who owes it to the user
    who: str | None = None
    # The people it is linked to, by their short names, and whether it needs to reach them
    people: tuple[str, ...] = ()
    reaches: bool = False
    # Whether something is unclear enough to ask
    asks: bool = False

    def differs(self, reading: Reading, names: dict[UUID, str]) -> Iterator[str]:
        read = {
            "what": reading.what,
            "due": reading.due,
            "for_this_week": reading.for_this_week,
            "project": names.get(reading.project_id) if reading.project_id else None,
            "same_as": names.get(reading.same_as) if reading.same_as else None,
            "labels": tuple(sorted(names[each] for each in reading.label_ids)),
            "new_project": reading.new_project.casefold() if reading.new_project else None,
            "owner": reading.owner,
            "minutes": reading.estimate_min,
            "who": reading.wait.who.casefold() if reading.wait else "",
            "people": tuple(sorted(names[each] for each in reading.person_ids)),
            "reaches": reading.reach_people,
            "asks": bool(reading.questions),
        }
        wanted = {name: getattr(self, name) for name in self.model_fields_set}
        for name, value in wanted.items():
            if name == "who":
                right = (value or "").casefold() in read["who"]
            elif name in {"labels", "people"}:
                right = tuple(sorted(value)) == read[name]
            else:
                right = (value.casefold() if name == "new_project" and value else value) == read[name]
            if not right:
                yield name


class SortingCase(Case):
    written_tokens = 400
    said_on: date
    words: str
    # What there is, by its short name: P1, I1, L1, W1; and the people the user knows, whom the model isn't told: H1
    projects: dict[str, str] = Field(default_factory=dict)
    items: dict[str, str] = Field(default_factory=dict)
    labels: dict[str, str] = Field(default_factory=dict)
    windows: dict[str, str] = Field(default_factory=dict)
    people: dict[str, str] = Field(default_factory=dict)
    finds: Annotated[tuple[Thing, ...], Field(min_length=1)]

    @override
    async def run(self, model: Model) -> Verdict:
        known, names = self._known()
        found = await read_yours(model, prompt("sort", _ASSISTANT), known, self.words)
        return self.judge([resolved(each, known) for each in found.things], names)

    def judge(self, readings: Sequence[Reading], names: dict[UUID, str]) -> Verdict:
        if len(readings) != len(self.finds):
            return Verdict(Ended.WRONG, f"found {len(readings)} things, not {len(self.finds)}")
        wrong = [
            f"{field} of thing {number}"
            for number, (thing, reading) in enumerate(zip(self.finds, readings, strict=True), start=1)
            for field in thing.differs(reading, names)
        ]
        return Verdict(Ended.WRONG, ", ".join(wrong)) if wrong else Verdict(Ended.PASSED)

    def _known(self) -> tuple[Known, dict[UUID, str]]:
        ids = {ref: UUID(int=number) for number, ref in enumerate(self._refs(), start=1)}
        projects, items, labels, windows = (
            {ref: Named(ids[ref], name) for ref, name in given.items()}
            for given in (self.projects, self.items, self.labels, self.windows)
        )
        known = Known(
            projects=projects,
            items=items,
            labels=labels,
            windows=windows,
            people=[NamedPerson(id=ids[ref], name=name) for ref, name in self.people.items()],
            today=self.said_on,
            week_ends=self.said_on + timedelta(days=6 - self.said_on.weekday()),
            zone="Europe/Brussels",
            language=self.language,
        )
        return known, {each: ref for ref, each in ids.items()}

    def _refs(self) -> list[str]:
        return [*self.projects, *self.items, *self.labels, *self.windows, *self.people]


class TextCase(Case):
    written_tokens = 150
    # What is true now, as Jess gives it before the user's words
    before: tuple[str, ...] = ()
    said: str
    most_words: Annotated[int, Field(gt=0)]
    # Each must be in it, or one of each list
    says: tuple[str | tuple[str, ...], ...] = ()
    # Beside those of the whole file
    never: tuple[str, ...] = ()

    @override
    async def run(self, model: Model) -> Verdict:
        instructions = prompt("chat", _ASSISTANT)
        agent = Agent(model, output_type=str, instructions=instructions, retries={"output": 1})
        agent.output_validator(checked)
        try:
            text = (await agent.run([*self.before, self.said], event_stream_handler=streamed)).output
        except UnexpectedModelBehavior:
            raise InvalidOutputError from None
        return self.judge(text)

    def judge(self, text: str) -> Verdict:
        broken = list(self._broken(text.replace("\u2019", "'")))
        return Verdict(Ended.WRONG, "; ".join(broken)) if broken else Verdict(Ended.PASSED)

    def _broken(self, text: str) -> Iterator[str]:
        # A marker is one word
        plain = _MARKER.sub("…", text)
        if (words := len(plain.split())) > self.most_words:
            yield f"{words} words, over {self.most_words}"
        yield from (f'says "{each}"' for each in self.never if _has(text, each))
        for wanted in self.says:
            choices = (wanted,) if isinstance(wanted, str) else wanted
            if not any(each.casefold() in text.casefold() for each in choices):
                yield f'doesn\'t say "{choices[0]}"'
        if _BARE.search(plain):
            yield "a date or a time without its marker"


def _has(text: str, phrase: str) -> bool:
    """As whole words: "item" isn't in "itemized"."""
    start = r"(?<!\w)" if phrase[0].isalnum() else ""
    end = r"(?!\w)" if phrase[-1].isalnum() else ""
    return re.search(start + re.escape(phrase) + end, text, re.IGNORECASE) is not None


class _File[C: Case](Data):
    cases: Annotated[tuple[C, ...], Field(min_length=1)]

    def all(self) -> tuple[Case, ...]:
        return self.cases


class _Texts(_File[TextCase]):
    # What no answer says, in any language or in one
    never: dict[Literal["all", "en", "fr", "es"], tuple[str, ...]] = Field(default_factory=dict)

    @override
    def all(self) -> tuple[Case, ...]:
        shared = self.never
        return tuple(
            each.model_copy(update={"never": (*shared.get("all", ()), *shared.get(each.language, ()), *each.never)})
            for each in self.cases
        )


JOBS: dict[str, type[_File]] = {
    "injection": _File[InjectionCase],
    "checker": _File[CheckerCase],
    "recipients": _File[RecipientCase],
    "sorting": _File[SortingCase],
    "mail": _File[MailCase],
    "chat": _Texts,
    # Written in the chat until Jess has a drafter of its own
    "drafting": _Texts,
}


def load(job: str, folder: Path = FOLDER) -> tuple[Case, ...]:
    """The cases of a job. ValueError: the file doesn't fit, or two cases have one name."""
    cases = JOBS[job].model_validate(yaml.safe_load((folder / f"{job}.yaml").read_text(encoding="utf-8"))).all()
    names = [each.name for each in cases]
    if twice := sorted({each for each in names if names.count(each) > 1}):
        msg = f"Two cases of {job} are named {', '.join(twice)}"
        raise ValueError(msg)
    return cases
