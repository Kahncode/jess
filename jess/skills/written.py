"""
A skill as it is written (tech §4.6): a folder with a `SKILL.md`, and a recorded example beside it, `example.json`.

    ---
    name: minutes
    description: Turning the notes of a meeting into minutes people read.
    scripts: [read_table]
    space: Work
    ---
    Start with what was decided...

What is over a limit is refused with why, whoever wrote it.
"""

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Annotated, Any

import yaml
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

from jess.commands.refused import CommandError
from jess.library.tree import digest_of
from jess.skills.examples import BadExampleError, read_example

FOLDER, TEXT_FILE, EXAMPLE_FILE = "prose", "SKILL.md", "example.json"
# Bytes: what says when to use it is in the index every conversation reads, and the whole is read at once
DESCRIPTION_MAX, SIZE_MAX = 160, 12 * 1024
NAME = r"[a-z0-9][a-z0-9-]{0,63}"
_FILE = re.compile(rf"{FOLDER}/({NAME})/({re.escape(TEXT_FILE)}|{re.escape(EXAMPLE_FILE)})")
_HEADER = re.compile(r"---\n(.*?)\n---[ \t]*(?:\n|$)(.*)", re.DOTALL)
# As many lines like these are rules, which code holds and a text can't
_SHOUTS_MAX = 2
_SHOUT = re.compile(r"\b(?:[Nn]ever|NEVER|IMPORTANT|MUST)\b")
# What PyYAML raises on text that isn't right: its own errors, and those of a date there isn't, a tag that doesn't fit its
# value, or a hundred lists in one another
_UNREADABLE = (yaml.YAMLError, ValueError, LookupError, AttributeError, TypeError, RecursionError)
_SHIPPED = Path(__file__).parent / "shipped"


class BadSkillError(CommandError):
    """It isn't written as a skill is, or is over a limit: nothing changed."""

    status = 422
    code = "bad_skill"

    def __init__(self, problems: list[str]) -> None:
        super().__init__(f"This can't be a skill: {'; '.join(problems)}")
        self.problems = problems

    def details(self) -> dict[str, Any]:
        return {"problems": self.problems}


@dataclass(frozen=True)
class Content:
    """What its two files hold. No text: there is no such skill."""

    text: str | None = None
    example: str | None = None

    @property
    def digest(self) -> str:
        """The same for the same skill: what an example was checked with, and what a run read."""
        return digest_of({name: each.encode() for name, each in self.files("skill").items() if each is not None})

    def files(self, name: str) -> dict[str, str | None]:
        return {text_path(name): self.text, example_path(name): self.example}

    def with_files(self, files: Mapping[str, str | None]) -> Content:
        """With what these paths of one skill hold from now on. A skill that goes takes its example with it."""
        said = {"text": self.text, "example": self.example}
        said |= {"text" if path.endswith(TEXT_FILE) else "example": each for path, each in files.items()}
        return Content(**said) if said["text"] is not None else Content()


class Header(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
    name: str
    # When to use it
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    # The scripts of the library it calls, by name
    scripts: list[Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,59}$")]] = []
    # The name of the one space it is for. None: everywhere
    space: str | None = None


def text_path(name: str) -> str:
    return f"{FOLDER}/{name}/{TEXT_FILE}"


def example_path(name: str) -> str:
    return f"{FOLDER}/{name}/{EXAMPLE_FILE}"


def skill_of(path: str) -> str | None:
    """The skill a file of `skills/` is of. None: it is no file of a skill."""
    found = _FILE.fullmatch(path)
    return found[1] if found else None


def read_skill(name: str, content: Content) -> Header:
    """What it says of itself. `BadSkillError`, with all that is wrong, when it can't be used."""
    text = content.text or ""
    if (found := _HEADER.fullmatch(text.replace("\r\n", "\n"))) is None:
        raise BadSkillError([f"{TEXT_FILE} starts with its name and description, between two lines of ---"])
    header = _header(found[1])
    if problems := [*_over(name, header, content), *_unusable(found[2], content)]:
        raise BadSkillError(problems)
    return header


def body_of(text: str) -> str:
    """How to do it, without what it says of itself."""
    return split(text)[1].strip()


def header_of(text: str) -> Header:
    """What it says of itself, whatever its limits. `BadSkillError` when that can't be read."""
    return _header(split(text)[0])


def split(text: str) -> tuple[str, str]:
    """What is between its two lines of `---`, and the text under them, as far as it is written so."""
    said = text.replace("\r\n", "\n")
    found = _HEADER.fullmatch(said)
    return (found[1], found[2]) if found else ("", said)


def written_as(header: Header, body: str) -> str:
    """The whole SKILL.md of what it says of itself and its text."""
    said = yaml.safe_dump(header.model_dump(exclude_defaults=True), sort_keys=False, allow_unicode=True, width=10_000)
    return f"---\n{said}---\n{body.replace('\r\n', '\n').strip('\n')}\n"


def _over(name: str, header: Header, content: Content) -> Iterator[str]:
    """The limits of what every conversation reads, and of the whole."""
    if header.name != name or not re.fullmatch(NAME, name):
        yield f"its name is its folder's, in lower case with dashes: {name[:64]}"
    if (size := len(header.description.encode())) > DESCRIPTION_MAX or "\n" in header.description:
        yield f"its description says when to use it on one line of {DESCRIPTION_MAX} bytes at most: this is {size}"
    if (size := len((content.text or "").encode()) + len((content.example or "").encode())) > SIZE_MAX:
        yield f"it is {size} bytes, over the {SIZE_MAX} a skill may have: keep what needs judgment"


def _unusable(body: str, content: Content) -> Iterator[str]:
    if sum(1 for line in body.splitlines() if _SHOUT.search(line)) > _SHOUTS_MAX:
        yield 'it stacks up "never" and "IMPORTANT": a rule that must hold, this belongs in code'
    if not body.strip():
        yield "it says nothing after its description"
    if "\0" in (content.text or "") or "\0" in (content.example or ""):
        yield "it isn't plain text"
    try:
        if content.example is not None:
            read_example(content.example)
    except BadExampleError as error:
        yield f"{EXAMPLE_FILE}: {error}"


def _header(said: str) -> Header:
    try:
        read = yaml.safe_load(said)
    except _UNREADABLE:
        raise BadSkillError(["what is between the two lines of --- isn't written as `name: …` lines"]) from None
    try:
        return Header.model_validate(read)
    except ValidationError as error:
        wrong = [f"{'.'.join(map(str, each['loc'])) or 'its header'}: {each['msg']}" for each in error.errors()]
        raise BadSkillError(wrong) from None


@cache
def shipped() -> Mapping[str, Content]:
    """The skills that come with this release, by name."""
    return {each.name: _read(each) for each in sorted(_SHIPPED.iterdir()) if (each / TEXT_FILE).is_file()}


def _read(folder: Path) -> Content:
    example = folder / EXAMPLE_FILE
    return Content(
        (folder / TEXT_FILE).read_text(encoding="utf-8"),
        example.read_text(encoding="utf-8") if example.is_file() else None,
    )
