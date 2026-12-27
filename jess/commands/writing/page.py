"""
The page "How you write" (features §14, D145), as text: what holds everywhere, then a part for each place and audience.

What code picks a part by, its channel, its account and who it is for, is typed, in a comment before the part. The rest
is your words. A file edited by hand is read the same: one that can't be is refused, never guessed at nor written over.
"""

import hashlib
import json
import re
from typing import Annotated
from uuid import UUID, uuid7

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from jess.commands.brain.known import one_line
from jess.commands.layer import CommandError
from jess.commands.people.views import Channel

# Characters of one part: about 500 tokens, and a draft gets two
PART_CAP = 2_000
MOST_PARTS = 30
TITLE = "# How you write"
EVERYWHERE = UUID(int=0)
EVERYWHERE_NAME = "Everywhere"
_MARK = "<!-- part: "
_PART = re.compile(r"^<!-- part: (?P<about>\{.*\}) -->\n## (?P<name>.+)$", re.MULTILINE)


class UnreadablePageError(CommandError):
    """The file was edited by hand into something that isn't the page any more: nothing is read nor written."""

    status = 503
    code = "writing_unreadable"

    def __init__(self) -> None:
        super().__init__("I can't read the page How you write as its file is now: put its parts back as they were")


def _words(text: str) -> str:
    """The page's own mark can't be a line of yours."""
    text = text.replace("\r\n", "\n").strip()
    if any(line.startswith(_MARK) for line in text.split("\n")):
        msg = f"A line can't start with {_MARK.strip()}"
        raise ValueError(msg)
    return text


# PostgreSQL stores no NUL, and a command's refusal quotes the text
PartText = Annotated[str, StringConstraints(pattern=r"^[^\x00]*$"), AfterValidator(_words)]
PartName = Annotated[str, Field(max_length=60), AfterValidator(one_line), Field(min_length=1)]


class About(BaseModel):
    """Where a part holds, and for whom. What it leaves out, it doesn't limit."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    channel: Channel | None = None
    # The connected account the text leaves from
    connection_id: UUID | None = None
    # In your words: "clients". Only a model can tell who is one, unless they are named below
    audience: Annotated[str, Field(max_length=200), AfterValidator(one_line)] = ""
    people: Annotated[tuple[UUID, ...], Field(max_length=100)] = ()
    companies: Annotated[tuple[UUID, ...], Field(max_length=100)] = ()

    @property
    def names_someone(self) -> bool:
        return bool(self.people or self.companies)


class NewPart(About):
    name: PartName
    text: PartText = ""


class Part(NewPart):
    id: UUID

    @property
    def version(self) -> str:
        """What a save must start from: another one after any change of this part."""
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()[:32]


class WritingPage(BaseModel):
    model_config = ConfigDict(frozen=True)
    # What holds everywhere
    everywhere: Part
    parts: tuple[Part, ...] = ()

    def every(self) -> tuple[Part, ...]:
        return (self.everywhere, *self.parts)

    def find(self, part_id: UUID) -> Part | None:
        return next((each for each in self.every() if each.id == part_id), None)

    def named(self, name: str) -> Part | None:
        return next((each for each in self.every() if each.name.casefold() == name.casefold()), None)

    def with_part(self, part: Part) -> WritingPage:
        """The part in its place, or at the end."""
        if part.id == EVERYWHERE:
            return self.model_copy(update={"everywhere": part})
        if self.find(part.id) is None:
            return self.model_copy(update={"parts": (*self.parts, part)})
        return self.model_copy(update={"parts": tuple(part if each.id == part.id else each for each in self.parts)})

    def without(self, part_id: UUID) -> WritingPage:
        return self.model_copy(update={"parts": tuple(each for each in self.parts if each.id != part_id)})

    def content(self) -> bytes:
        blocks = [TITLE, self.everywhere.text]
        for each in self.parts:
            about = each.model_dump(mode="json", include={"id", *About.model_fields}, exclude_defaults=True)
            blocks += [f"{_MARK}{json.dumps(about, ensure_ascii=False)} -->\n## {each.name}", each.text]
        return ("\n\n".join(block for block in blocks if block) + "\n").encode()


def everywhere(text: str = "") -> Part:
    return Part(id=EVERYWHERE, name=EVERYWHERE_NAME, text=text)


def new_part(new: NewPart) -> Part:
    return Part(id=uuid7(), **new.model_dump())


def read_content(content: bytes | None) -> WritingPage:
    """None: there is no page yet, so nothing is said of how you write."""
    if content is None:
        return WritingPage(everywhere=everywhere())
    try:
        text = content.decode().replace("\r\n", "\n")
        starts = list(_PART.finditer(text))
        ends = [*(each.start() for each in starts), len(text)]
        first = text[: ends[0]].strip().removeprefix(TITLE)
        parts = tuple(
            Part(**json.loads(each["about"]), name=each["name"], text=text[each.end() : end])
            for each, end in zip(starts, ends[1:], strict=True)
        )
        page = WritingPage(everywhere=everywhere(first), parts=parts)
    except (ValueError, TypeError, ValidationError) as error:
        raise UnreadablePageError from error
    if len({each.id for each in page.every()}) != len(page.every()):
        raise UnreadablePageError
    return page
