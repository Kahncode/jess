"""
Two skills that ask for the same made one, by itself (tech §4.6): only when code can tell that nothing it asks for changes.

The one that stays keeps its instructions word for word: when it is for may be said anew. And the recorded example of
each came out under the text that stays. Any other merge is a draft (`jess.commands.library.drafts`), which has the one
that stays and those that go. Either way, whoever reads one that went reads the one that is left.
"""

from typing import Self

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.in_runs import run_at_work
from jess.commands.layer import Actor, CommandError, Done, execute
from jess.commands.library.changing import ClaimedChangeError
from jess.commands.library.drafts import Why
from jess.commands.skills.recorded import content_of, read_rows, write_merged
from jess.commands.skills.relying import note_check, passed
from jess.commands.skills.writing import EXAMPLE, SkillCommand, WriteSkill, refuse_locked
from jess.db.skill_models import SkillRow
from jess.skills.written import Content, body_of, read_skill


class AsksForMoreError(CommandError):
    """Nothing shows that the one that stays asks for all that both did: it can only wait for you."""

    code = "asks_for_more"

    def __init__(self) -> None:
        super().__init__("One of the two asks for something the other doesn't, or has no example that shows it")


def examples_to_pass(stays: SkillRow, gone: SkillRow, text: str) -> tuple[Content, Content] | None:
    """What must come out before `gone` becomes part of the skill of this text. None: that alone wouldn't show it."""
    mine, theirs = content_of(stays), content_of(gone)
    if stays.space_id != gone.space_id or mine.example is None or theirs.example is None:
        return None
    before, after = read_skill(stays.name, mine), read_skill(stays.name, Content(text, mine.example))
    same = before.model_copy(update={"description": after.description}) == after
    if not same or not {*gone.scripts} <= {*stays.scripts} or body_of(mine.text or "") != body_of(text):
        return None
    return Content(text, mine.example), Content(text, theirs.example)


class MergeSkills(SkillCommand[None]):
    """The skill `gone` becomes part of the skill `name`, whose text says when to use it from now on."""

    command = "skills.merge"
    name: str
    gone: str
    text: str
    why: Why

    async def apply(self, session: AsyncSession) -> Done[None]:
        run = await run_at_work(session)
        if run is not None and run.tainted:
            raise ClaimedChangeError
        rows = await read_rows(session)
        stays, gone = rows.get(self.name), rows.get(self.gone)
        if stays is None or gone is None or stays is gone or None in (stays.text, gone.text):
            raise AsksForMoreError
        for name in (self.name, self.gone):
            refuse_locked(rows.get(name))
        needed = examples_to_pass(stays, gone, self.text)
        if needed is None or not all([await passed(session, each.digest) for each in needed]):
            raise AsksForMoreError
        summary = f"Made the skill {self.gone} part of {self.name}: {self.why}"
        await write_merged(session, self.name, needed[0], [self.gone], summary)
        return Done(summary, None, stays.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await execute(session, await WriteSkill.example(session), actor=Actor.JESS)
        text = str(EXAMPLE.text)
        other = WriteSkill(
            name="notes", text=text.replace("name: minutes", "name: notes"), recorded=EXAMPLE.example, why="the same"
        )
        await execute(session, other, actor=Actor.JESS)
        await note_check(session, EXAMPLE.digest, came_out=True)
        return cls(name="minutes", gone="notes", text=text, why="they ask for the same")
