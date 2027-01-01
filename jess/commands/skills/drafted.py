"""
A change to a skill that waits, as you look at it (features §17): what would be different in its text, and that text to edit.

What it shows are words of the skill: a line of code in one is left out, as nobody is asked about code.
"""

import difflib
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.library.drafts import BadDraftError, DraftKind, DraftView, read_draft
from jess.commands.library.files import in_files
from jess.commands.library.using_drafts import on_what_is_in_use
from jess.commands.skills.files import skill_files
from jess.commands.skills.recorded import content_of, read_rows, settle, shipped_of
from jess.commands.skills.text import SkillText, as_text
from jess.db.library_models import LibraryDraftFile
from jess.db.skill_models import SkillRow
from jess.library.plain import without_code
from jess.skills import written
from jess.skills.merging import kept_against
from jess.skills.written import Content, skill_of

_SHOWN = 6
_WORD = re.compile(r"\s+|[^\s]+")


class Differs(StrEnum):
    SAME = "same"
    NEW = "new"
    GONE = "gone"


class LinePiece(BaseModel):
    how: Differs
    text: str


class StaysYours(BaseModel):
    text: str
    # What the update wanted in its place. None: nothing
    wanted: str | None


class SkillDraft(BaseModel):
    # As it would be, to edit before it is used. None: the skill would go
    text: SkillText | None
    # The lines that would differ, the first few, each in pieces
    lines: list[list[LinePiece]]
    # How many more there are
    more: int
    # Of a release put together with yours: the first few lines that stay as you wrote them
    stays: list[StaysYours]


@dataclass(frozen=True)
class AsUsed:
    # The skill that changes, or that stays when others become part of it
    name: str
    content: Content
    gone: tuple[str, ...]


def by_skill[T](files: Mapping[str, T]) -> dict[str, dict[str, T]]:
    found: dict[str, dict[str, T]] = {}
    for path, content in files.items():
        found.setdefault(str(skill_of(path)), {})[path] = content
    return found


async def draft_as_used(
    session: AsyncSession, view: DraftView, files: list[LibraryDraftFile], rows: Mapping[str, SkillRow]
) -> AsUsed:
    """The draft put on what is in use now. `DraftOutdatedError` when it can't be."""
    if view.kind is not DraftKind.SKILL:
        raise BadDraftError(view.paths[0])
    now = {name: content_of(rows.get(name)) for name in sorted(view.names)}
    held = {path: each.encode() for name in now for path, each in now[name].files(name).items() if each is not None}
    repo = skill_files(session).repo
    wanted = await in_files(lambda: on_what_is_in_use(repo, files, held))
    texts = {path: None if each is None else each.decode() for path, each in wanted.items()}
    contents = {name: now[name].with_files(of) for name, of in by_skill(texts).items()}
    name = max(contents, key=lambda each: contents[each].text is not None)
    return AsUsed(name, contents.pop(name), tuple(sorted(contents)))


async def skill_draft(session: AsyncSession, draft_id: UUID) -> SkillDraft:
    await settle(session)
    view, files = await read_draft(session, draft_id)
    rows = await read_rows(session)
    used = await draft_as_used(session, view, files, rows)
    name, content, row = used.name, used.content, rows.get(used.name)
    now = content_of(row)
    lines = list(_changed(_words(name, row, now), _words(name, row, content)))
    for each in used.gone:
        lines += _changed(_words(each, rows.get(each), content_of(rows.get(each))), [])
    return SkillDraft(
        text=None if content.text is None else as_text(name, row, content),
        lines=lines[:_SHOWN],
        more=max(0, len(lines) - _SHOWN),
        stays=_stays(name, row, now) if view.of_release and row is not None else [],
    )


def _words(name: str, row: SkillRow | None, content: Content) -> list[str]:
    """Its lines but those of code, when to use it first."""
    if content.text is None:
        return []
    said = as_text(name, row, content)
    return [each for each in without_code([said.description, *said.body.splitlines()]) if each.strip()]


def _stays(name: str, row: SkillRow, now: Content) -> list[StaysYours]:
    """What you wrote that the version you started from hasn't."""
    release = written.shipped().get(name, Content(None, None))
    base, yours, theirs = (_words(name, row, each) for each in (shipped_of(row), now, release))
    return [StaysYours(text=text, wanted=wanted) for text, wanted in kept_against(base, yours, theirs)][:_SHOWN]


def _changed(was: list[str], now: list[str]) -> Iterator[list[LinePiece]]:
    """Each line that differs, one that was changed beside what it was."""
    for tag, start, end, from_, to in difflib.SequenceMatcher(None, was, now, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        gone, new = was[start:end], now[from_:to]
        both = min(len(gone), len(new))
        yield from (_pieces(*pair) for pair in zip(gone[:both], new[:both], strict=True))
        yield from ([LinePiece(how=Differs.GONE, text=each)] for each in gone[both:])
        yield from ([LinePiece(how=Differs.NEW, text=each)] for each in new[both:])


def _pieces(was: str, now: str) -> list[LinePiece]:
    old, new = _WORD.findall(was), _WORD.findall(now)
    found: list[LinePiece] = []
    for tag, start, end, from_, to in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag == "equal":
            found.append(LinePiece(how=Differs.SAME, text="".join(old[start:end])))
            continue
        for how, text in ((Differs.GONE, "".join(old[start:end])), (Differs.NEW, "".join(new[from_:to]))):
            if text:
                found.append(LinePiece(how=how, text=text))
    return found
