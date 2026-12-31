"""Your own change to a skill in the Brain (features §17): in use at once when it can be a skill, kept apart otherwise."""

from typing import Annotated, Self

from pydantic import StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Done, NotForRunsError, execute
from jess.commands.library.editing import ChangedMeanwhileError, VersionNotFoundError
from jess.commands.library.files import in_files
from jess.commands.skills.files import skill_files
from jess.commands.skills.recorded import (
    NoSuchSkillError,
    content_of,
    keep_aside,
    read_rows,
    settle,
    write,
)
from jess.commands.skills.text import SkillText, rewritten, seen_of
from jess.commands.skills.writing import SkillCommand, WriteSkill
from jess.db.fencing import fence_of
from jess.skills.written import (
    BadSkillError,
    Content,
    example_path,
    read_skill,
    text_path,
)

Commit = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]


class EditSkill(SkillCommand[None]):
    """Your skill from now on. One that can't be used is kept, and the version before goes on being used. Only you do."""

    command = "skills.edit"
    only_yours = True
    name: str
    text: SkillText
    # Of what you began from: its digest
    version: str

    async def apply(self, session: AsyncSession) -> Done[None]:
        if fence_of(session) is not None:
            raise NotForRunsError(self.command)
        skills = await settle(session)
        if (row := skills.rows.get(self.name)) is None or (row.text is None and row.problem is None):
            raise NoSuchSkillError(self.name)
        was = seen_of(skills, row)
        if was.digest != self.version:
            raise ChangedMeanwhileError
        content = rewritten(self.name, row, was, self.text)
        summary = f"Changed the skill {self.name}"
        if content == was:
            return Done(summary, None, row.space_id)
        try:
            read_skill(self.name, content)
            await write(session, self.name, content, summary)
        except BadSkillError as error:
            summary = f"Kept your change to the skill {self.name}, which isn't in use"
            await keep_aside(session, self.name, content, error, summary)
        return Done(summary, None, (await read_rows(session))[self.name].space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await execute(session, await WriteSkill.example(session), actor=Actor.JESS)
        version = content_of((await read_rows(session))["minutes"]).digest
        return cls(name="minutes", text=SkillText(description="Minutes of a meeting.", body="Short."), version=version)


class GoBackSkill(SkillCommand[None]):
    """A version of it from before, in use from now on. `BadSkillError` when it can't be used now. Only you do."""

    command = "skills.go_back"
    only_yours = True
    name: str
    commit: Commit

    async def apply(self, session: AsyncSession) -> Done[None]:
        if fence_of(session) is not None:
            raise NotForRunsError(self.command)
        files = skill_files(session)
        paths = text_path(self.name), example_path(self.name)
        text, example = await in_files(lambda: [files.repo.content_at(self.commit, files.area, path) for path in paths])
        if text is None:
            raise VersionNotFoundError
        content = Content(
            text.decode("utf-8", "replace"), None if example is None else example.decode("utf-8", "replace")
        )
        summary = f"Went back to an earlier version of the skill {self.name}"
        await write(session, self.name, content, summary)
        return Done(summary, None, (await read_rows(session))[self.name].space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await execute(session, await WriteSkill.example(session), actor=Actor.JESS)
        files = skill_files(session)
        (first,) = await in_files(lambda: files.repo.history(files.area, text_path("minutes"), 1))
        version = content_of((await read_rows(session))["minutes"]).digest
        text = SkillText(description="Minutes of a meeting.", body="Short.")
        await execute(session, EditSkill(name="minutes", text=text, version=version), actor=Actor.YOU)
        return cls(name="minutes", commit=first.id)
