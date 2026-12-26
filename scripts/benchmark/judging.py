"""What every case of the benchmark is, and how its answer can end."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai.models import Model

type Language = Literal["en", "fr", "es"]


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
    name: Annotated[str, Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]
    language: Language

    @abstractmethod
    async def run(self, model: Model) -> Verdict:
        """Ask the model, and judge its answer. A `ModelCallError` when it gives none."""
