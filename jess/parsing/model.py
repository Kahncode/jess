"""What reading a file is given and answers. The answer comes from a process that a file may have taken over."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

MEGABYTE = 1024 * 1024


@dataclass(frozen=True)
class Limits:
    seconds: float = 60
    # Of address space: Python and the parsers take about 100 MB of it
    memory_bytes: int = 640 * MEGABYTE
    # Of the answer, its pictures included
    output_bytes: int = 64 * MEGABYTE
    # Of a PDF or a presentation, with what is attached to an email
    pages: int = 500
    # Scanned pages, and pictures attached to an email
    pictures: int = 50
    # What the archives in it hold, unpacked, all together
    unpacked_bytes: int = 200 * MEGABYTE
    characters: int = 2_000_000


class Problem(StrEnum):
    TOOK_TOO_LONG = "took_too_long"
    TOO_MUCH_MEMORY = "too_much_memory"
    TOO_MUCH_INSIDE = "too_much_inside"
    TOO_MANY_PAGES = "too_many_pages"
    PROTECTED = "protected"
    DAMAGED = "damaged"
    CANT_CONFINE = "cant_confine"
    # It crashed, or answered what no reading answers
    STOPPED = "stopped"


_SAID = {
    Problem.TOOK_TOO_LONG: "This file takes too long to read",
    Problem.TOO_MUCH_MEMORY: "This file needs too much memory to read",
    Problem.TOO_MUCH_INSIDE: "There is too much in this file for me to read",
    Problem.TOO_MANY_PAGES: "This file has too many pages or pictures for me to read",
    Problem.PROTECTED: "This file is protected by a password",
    Problem.DAMAGED: "This file is damaged, so I can't read it",
    Problem.CANT_CONFINE: "I can't read files safely on this machine, so I haven't opened this one",
    Problem.STOPPED: "I had to stop reading this file: something in it goes wrong",
}


class ParseError(Exception):
    def __init__(self, problem: Problem) -> None:
        super().__init__(_SAID[problem])
        self.code = problem.value


def _no_nul(text: str) -> str:
    if "\0" in text:
        msg = "A NUL in a text"
        raise ValueError(msg)
    return text


Text = Annotated[str, AfterValidator(_no_nul)]


class _Answer(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", ser_json_bytes="base64", val_json_bytes="base64")


class Picture(_Answer):
    media_type: Literal["image/png", "image/jpeg", "image/webp", "image/gif", "image/heic"]
    content: bytes


class Part(_Answer):
    """A page, a slide, a sheet, or all of a text. With `picture`, its words are still to be read in it."""

    label: Annotated[Text, StringConstraints(max_length=300)]
    text: Text
    picture: Picture | None = None


class Parsed(_Answer):
    # By its content
    media_type: Annotated[str, StringConstraints(pattern=r"^[a-z]+/[a-z0-9.+-]{1,100}$")]
    # False: a kind that can't be read yet
    readable: bool
    parts: list[Part] = []


class Reply(_Answer):
    """What the process writes: one of the two."""

    parsed: Parsed | None = None
    problem: Problem | None = None
