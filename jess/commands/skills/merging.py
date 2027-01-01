"""
Two skills that ask for the same made one, by itself (tech §4.6).

The recorded example of each comes out under the text that stays, so nothing one of them was checked for is lost.
Whoever reads the one that went reads the one that is left.
"""

from typing import Self

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.in_runs import run_at_work
from jess.commands.layer import Actor, CommandError, Done, execute
from jess.commands.library.changing import ClaimedChangeError
from jess.commands.library.drafts import Why
from jess.commands.library.own_changes import InWords
from jess.commands.skills.recorded import content_of, read_rows, write_merged
from jess.commands.skills.relying import note_check, passed
from jess.commands.skills.writing import EXAMPLE, SkillCommand, WriteSkill, note_skill_change, refuse_locked
from jess.db.skill_models import SkillRow
from jess.skills.written import Content


class AsksForMoreError(CommandError):
    """An example of one of the two doesn't come out under the text that stays, or they aren't for the same space."""

    code = "asks_for_more"

    def __init__(self) -> None:
        super().__init__("One of the two asks for something the text that stays doesn't")


def examples_to_pass(stays: SkillRow, gone: SkillRow, text: str) -> list[Content]:
    """What must come out before `gone` becomes part of the skill of this text. Empty: neither has an example."""
    return [Content(text, each.example) for each in (stays, gone) if each.example is not None]


class MergeSkills(SkillCommand[None]):
    """The skill `gone` becomes part of the skill `name`, whose text says when to use it from now on."""

    command = "skills.merge"
    name: str
    gone: str
    text: str
    why: Why
    said: InWords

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
        if stays.space_id != gone.space_id or not all([await passed(session, each.digest) for each in needed]):
            raise AsksForMoreError
        was, now = content_of(stays), Content(self.text, stays.example or gone.example)
        summary = f"Made the skill {self.gone} part of {self.name}: {self.why}"
        await write_merged(session, self.name, now, [self.gone], summary)
        await note_skill_change(session, self.name, self.said, was, now)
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
        said = InWords(source="upkeep", why="They ask for the same", different="One way", before="Two", after="One")
        return cls(name="minutes", gone="notes", text=text, why=said.why, said=said)
