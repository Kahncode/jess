"""
Writing a skill (tech §4.6): held to its limits, and in use at once. After reading someone else's words, it waits for you.

That is how a skill from outside comes in: fetched or added as a file, it is someone else's words, checked and marked, and
what Jess writes from it is its own version, a draft.
"""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, StringConstraints
from sqlalchemy import select

from jess.commands.library.changing import ReadFirstError
from jess.commands.library.drafts import Different, DraftKind, Example, KeepDraft, Why, plain_text
from jess.commands.skills.recorded import NoSuchSkillError, content_of, settle
from jess.commands.skills.uses import note_use
from jess.commands.skills.writing import WriteSkill
from jess.commands.workspaces.kept import is_tainted
from jess.db.skill_models import SkillRow, SkillUse
from jess.outside.sources import Whose, declare
from jess.skills.written import NAME, Content, read_skill, text_path
from jess.tools.registry import NOT_SUB_RUNS, Call, Result, tool
from jess.tools.scripts_writing import SayWhatChangesError
from jess.tools.skills import Wanting

_MOST = 60_000


class WriteWanted(Wanting):
    name: Annotated[str, StringConstraints(pattern=f"^{NAME}$")]
    # The whole SKILL.md, from now on. Null: the skill goes
    text: Annotated[str, StringConstraints(max_length=_MOST)] | None
    # The whole example.json. Null: the one it has stays
    example: Annotated[str, StringConstraints(max_length=_MOST)] | None = None
    # In a few plain words: "you want minutes shorter"
    why: Why
    # Only when it waits for the user: what would be different, in plain words, with one example
    different: Different | None = None
    before: Example | None = None
    after: Example | None = None


class SkillWritten(BaseModel):
    name: str
    # It waits for the user instead: nothing changed yet
    waits: UUID | None = None
    # A routine, or anything done outside Jess, can't rely on it: it has no recorded example
    needs_example: bool


declare(SkillWritten, Whose.YOURS)


class SkillReadFirstError(ReadFirstError):
    def __init__(self, name: str) -> None:
        super().__init__([text_path(name)])
        self.args = ("Read it with skills_read first, as it is now, then write it again",)


@tool(
    "skills_write",
    "Write a skill, or change one, for what needs judgment or language and will serve again. What code can work out is a"
    " script instead (scripts_write), with a short skill around it when a part needs judgment. The text is a whole"
    " SKILL.md: between two lines of ---, `name`, `description` (when to use it, 160 bytes at most), and if it needs"
    " them `scripts: [names]` and `space: name`; then how to do it, each rule with its reason. 12 KB at most in all. The"
    ' example is one recorded input with the answers it must come to: {"given": "…", "answer": {"decided": {"asks":'
    ' "How many things were decided", "is": 2}, "tone": {"asks": "Its tone", "is": "plain", "one_of": ["plain",'
    ' "formal"]}}}. A routine, and anything done outside Jess, uses a skill only once its example passed.',
    WriteWanted,
    given_to=NOT_SUB_RUNS,
    answers=SkillWritten,
    commands=(WriteSkill, KeepDraft),
)
async def write(call: Call, wanted: WriteWanted) -> Result:
    name, text = wanted.name, None if wanted.text is None else plain_text(wanted.text)
    async with call.transaction() as session:
        skills = await settle(session)
        now, row = skills.in_use(name), skills.rows.get(name)
        if text is None and now.text is None:
            raise NoSuchSkillError(name)
        query = select(SkillUse).where(SkillUse.run_id == call.held.id, SkillUse.skill == name)
        read = (await session.execute(query)).scalar_one_or_none()
        there = row is not None and (now.text is not None or row.problem is not None)
        if row is not None and there and not _was_read(read, now, row):
            raise SkillReadFirstError(name)
        waits = await is_tainted(session, call.held)
    # With a change by hand that isn't in use, the user's own example beside it, which this write takes the place of
    edit = skills.folder.get(name, Content()) if row is not None and row.problem else Content()
    example = wanted.example or edit.example or now.example
    content = Content(text, example) if text is not None else Content()
    if text is not None:
        read_skill(name, content)
    needs_example = text is not None and content.example is None
    if content == now:
        return Result("Nothing changed: it says this already", SkillWritten(name=name, needs_example=needs_example))
    if waits:
        return await _to_wait(call, wanted, content, now)
    done = await call.execute(WriteSkill(name=name, text=content.text, recorded=content.example, why=wanted.why))
    async with call.transaction() as session:
        if (row := (await settle(session)).rows.get(name)) is not None and content_of(row) == content:
            await note_use(session, call.held, row)
    return Result(done.summary or "Nothing changed", SkillWritten(name=name, needs_example=needs_example))


def _was_read(read: SkillUse | None, now: Content, row: SkillRow) -> bool:
    """As it is now, the user's change by hand beside it too."""
    return read is not None and (read.digest, read.seen) == (now.digest if now.text else None, row.seen)


async def _to_wait(call: Call, wanted: WriteWanted, content: Content, now: Content) -> Result:
    if wanted.different is None or wanted.before is None or wanted.after is None:
        raise SayWhatChangesError
    was = now.files(wanted.name)
    draft = KeepDraft(
        kind=DraftKind.SKILL,
        files={path: each for path, each in content.files(wanted.name).items() if each != was[path]},
        why=wanted.why,
        different=wanted.different,
        before=wanted.before,
        after=wanted.after,
    )
    kept = await call.execute(draft)
    needs_example = content.text is not None and content.example is None
    said = SkillWritten(name=wanted.name, waits=kept.value.id, needs_example=needs_example)
    return Result("Kept a change to a skill for the user to look at", said)
