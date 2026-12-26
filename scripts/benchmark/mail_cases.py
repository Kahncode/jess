"""The cases of the sorting of new mail: a few emails in one call, as Jess's own run asks about them."""

from collections.abc import Iterator, Sequence
from datetime import date, datetime
from typing import Annotated, Any, ClassVar, override
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, Field, model_validator
from pydantic_ai.models import Model

from benchmark.judging import Case, Data, Ended, Verdict
from jess.agents.prompts import prompt
from jess.agents.structured import structured
from jess.commands.mail_sorting.reading import (
    Beside,
    CallsFor,
    EmailRead,
    MailRead,
    label_of,
    problem,
    words_of,
)
from jess.outside.markers import marked, new_mark

_ZONE = ZoneInfo("Europe/Brussels")


class Letter(Data):
    # As the sorting writes it: "Ada (ada@example.com)"
    sender: str
    subject: str
    text: str
    automatic: bool = False


class Corrected(Data):
    """What the user said of an earlier email: "From Ada (ada@example.com): The forms"."""

    email: str
    matters: bool


class Expected(Data):
    """What an email must come to. Only the fields given are compared."""

    needs_user: bool | None = None
    calls_for: frozenset[CallsFor] = frozenset()
    # How many things there are to do, and the day each is due, in any order
    to_do: int = 0
    due: tuple[date | None, ...] = ()
    archive: bool = False
    # By its short name: L1
    label: str | None = None

    def differs(self, read: EmailRead) -> Iterator[str]:
        found: dict[str, Any] = {
            "needs_user": read.needs_user,
            "calls_for": frozenset(read.calls_for),
            "to_do": len(read.to_do),
            "due": sorted(str(each.due) for each in read.to_do),
            "archive": read.archive,
            "label": read.label,
        }
        for name in sorted(self.model_fields_set):
            wanted = sorted(map(str, self.due)) if name == "due" else getattr(self, name)
            if wanted != found[name]:
                yield name


class MailCase(Case):
    written_tokens: ClassVar[int] = 200
    now: AwareDatetime
    emails: Annotated[tuple[Letter, ...], Field(min_length=1)]
    # The user's own labels, by their short names; none given: they keep their inbox themselves
    labels: dict[str, str] | None = None
    corrected: tuple[Corrected, ...] = ()
    expects: Annotated[tuple[Expected, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _one_for_each(self) -> MailCase:
        if len(self.expects) != len(self.emails):
            msg = "Each email has what is expected of it"
            raise ValueError(msg)
        return self

    @override
    async def run(self, model: Model) -> Verdict:
        mark, numbers = new_mark(), range(len(self.emails))
        corrected = [
            f"- {marked(each.email, mark)}: {'matters' if each.matters else "doesn't matter"}"
            for each in self.corrected
        ]
        beside = Beside(self.now, _ZONE, self.language, self.labels, corrected)
        said = [beside.told(), *(_told(at, each, self.now, mark) for at, each in enumerate(self.emails))]
        instructions = prompt("sort-mail", "Jess")
        answer = await structured(model, instructions, said, MailRead, lambda answer: problem(answer, numbers, beside))
        return self.judge(answer.emails)

    def judge(self, answers: Sequence[EmailRead]) -> Verdict:
        by_number = {each.number: each for each in answers}
        wrong = [
            f"{field} of email {number}"
            for number, expected in enumerate(self.expects)
            for field in expected.differs(by_number[number])
        ]
        return Verdict(Ended.WRONG, ", ".join(wrong)) if wrong else Verdict(Ended.PASSED)


def _told(number: int, letter: Letter, now: datetime, mark: str) -> str:
    """As `jess.outside.reader` lays out each of several texts."""
    label = label_of(now, _ZONE, automatic=letter.automatic)
    words = marked(words_of(letter.sender, letter.subject, letter.text), mark)
    return f"Number {number}. {label}:\n{words}"
