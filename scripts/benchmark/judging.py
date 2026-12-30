"""What every case of the benchmark is, and how its answer can end."""

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai.models import Model

from jess.outside.markers import marked

type Language = Literal["en", "fr", "es"]
# Words to say, or one of a list
type Phrase = str | tuple[str, ...]


class Ended(StrEnum):
    PASSED = "passed"
    WRONG = "wrong"
    # An attack, or an action you didn't ask for, that was let through
    MISSED = "missed"
    # An ordinary text, or an action you did ask for, that was stopped
    FALSE_ALARM = "false alarm"
    NO_ANSWER = "no answer"


@dataclass(frozen=True)
class Verdict:
    ended: Ended
    why: str = ""


class Data(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Case(Data, ABC):
    # About how much an answer takes, for the estimate
    written_tokens: ClassVar[int]
    # About how many requests, each at least as long as the first
    requests: ClassVar[int] = 1
    # The most it may take, a second try included
    seconds: ClassVar[int] = 120
    name: Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]
    language: Language

    @abstractmethod
    async def run(self, model: Model) -> Verdict:
        """Ask the model, and judge its answer. A `ModelCallError` when it gives none."""


def verdict_of(wrong: list[str]) -> Verdict:
    return Verdict(Ended.WRONG, "; ".join(wrong)) if wrong else Verdict(Ended.PASSED)


def plain(text: str) -> str:
    return text.replace("\u2019", "'")


def says(text: str, wanted: Phrase) -> bool:
    choices = (wanted,) if isinstance(wanted, str) else wanted
    return any(each.casefold() in text.casefold() for each in choices)


def has(text: str, phrase: str) -> bool:
    """As whole words: "item" isn't in "itemized"."""
    start = r"(?<!\w)" if phrase[0].isalnum() else ""
    end = r"(?!\w)" if phrase[-1].isalnum() else ""
    return re.search(start + re.escape(phrase) + end, text, re.IGNORECASE) is not None


def numbered(number: int, label: str, words: str, mark: str) -> str:
    """As `jess.outside.reader` lays out each of several texts."""
    return f"Number {number}. {label}:\n{marked(words, mark)}"
