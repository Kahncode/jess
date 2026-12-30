"""
Writing a skill, pinning one, and using a change to one that waited (tech §4.6).

One is held to its limits whoever writes it (`jess.skills.written`). After reading someone else's words, a run's change
only waits.
"""

from collections.abc import Mapping
from typing import Self
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.in_runs import run_at_work
from jess.commands.layer import Actor, Command, CommandError, Done, NotForRunsError, execute
from jess.commands.library.changing import ClaimedChangeError
from jess.commands.library.drafts import BadDraftError, DraftKind, KeepDraft, Why, read_draft, remove_draft
from jess.commands.library.files import in_files
from jess.commands.library.using_drafts import on_what_is_in_use
from jess.commands.skills.files import skill_files
from jess.commands.skills.recorded import NoSuchSkillError, content_of, read_rows, settle, write, write_merged
from jess.commands.skills.shipping import as_shipped
from jess.db.fencing import fence_of
from jess.db.skill_models import SkillRow
from jess.skills import written
from jess.skills.written import Content, read_skill, skill_of

EXAMPLE = Content(
    "---\nname: minutes\ndescription: Turning the notes of a meeting into minutes.\n---\nStart with what was decided.\n",
    '{"given": "We chose the blue one.", "answer": {"decided": {"asks": "How many things were decided", "is": 1}}}\n',
)


class EditWaitsError(CommandError):
    """Your change by hand isn't in use, and the draft would write over it: the draft stays, and nothing changed."""

    code = "edit_waits"

    def __init__(self, name: str, problem: str) -> None:
        super().__init__(f"Your own change to the skill {name} isn't in use yet, so mend it first: {problem}")


class SkillLockedError(CommandError):
    status = 403
    code = "locked"

    def __init__(self, name: str) -> None:
        super().__init__(f"The user locked the skill {name}: only they change it")


def refuse_locked(rows: Mapping[str, SkillRow], name: str) -> None:
    if (row := rows.get(name)) is not None and row.locked:
        raise SkillLockedError(name)


class SkillCommand[T](Command[T]):
    """What you changed by hand is recorded first, as your own change."""

    async def prepare(self, session: AsyncSession) -> None:
        await settle(session)


class WriteSkill(SkillCommand[None]):
    """The skill from now on. No text: it goes, with its example."""

    command = "skills.write"
    name: str
    text: str | None
    # Its `example.json`
    recorded: str | None = None
    why: Why

    async def apply(self, session: AsyncSession) -> Done[None]:
        run = await run_at_work(session)
        if run is not None and run.tainted:
            raise ClaimedChangeError
        content = Content(self.text, self.recorded) if self.text is not None else Content()
        rows = await read_rows(session)
        if content.text is None and content_of(rows.get(self.name)).text is None:
            raise NoSuchSkillError(self.name)
        refuse_locked(rows, self.name)
        verb = "Removed" if content.text is None else "Changed" if self.name in rows else "Wrote"
        summary = f"{verb} the skill {self.name}: {self.why}"
        if content != content_of(rows.get(self.name)):
            await write(session, self.name, content, summary)
        space_id = (await read_rows(session))[self.name].space_id if content.text is not None else None
        return Done(summary, None, space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        # Those that come with Jess are there first
        await settle(session)
        return cls(name="minutes", text=EXAMPLE.text, recorded=EXAMPLE.example, why="you take notes in meetings")


class PinSkill(SkillCommand[None]):
    """Pinned, it is never parked, however long nothing uses it. Only you do."""

    command = "skills.pin"
    only_yours = True
    name: str
    pinned: bool

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = (await read_rows(session)).get(self.name)
        if row is None or row.text is None:
            raise NoSuchSkillError(self.name)
        await session.execute(update(SkillRow).where(SkillRow.name == self.name).values(pinned=self.pinned))
        return Done(f"{'Pinned' if self.pinned else 'Unpinned'} the skill {self.name}", None, row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await execute(session, await WriteSkill.example(session), actor=Actor.JESS)
        return cls(name="minutes", pinned=True)


class LockSkill(SkillCommand[None]):
    """Locked, nothing of Jess's changes it: neither a run, nor the weekly upkeep, nor a release. Only you do."""

    command = "skills.lock"
    only_yours = True
    name: str
    locked: bool

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = (await read_rows(session)).get(self.name)
        if row is None or row.text is None:
            raise NoSuchSkillError(self.name)
        await session.execute(update(SkillRow).where(SkillRow.name == self.name).values(locked=self.locked))
        return Done(f"{'Locked' if self.locked else 'Unlocked'} the skill {self.name}", None, row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await execute(session, await WriteSkill.example(session), actor=Actor.JESS)
        return cls(name="minutes", locked=True)


async def check_draft(session: AsyncSession, files: Mapping[str, str | None]) -> None:
    """A change to one skill, which could be used as it is. Those that go beside it become part of it."""
    if other := next((path for path in files if skill_of(path) is None), None):
        raise BadDraftError(other)
    rows = await read_rows(session)
    changed = {name: content_of(rows.get(name)).with_files(of) for name, of in _by_skill(files).items()}
    stay = [name for name, content in changed.items() if content.text is not None]
    if len(changed) > 1 and len(stay) != 1:
        raise BadDraftError(max(files))
    for name in stay:
        read_skill(name, changed[name])


def _by_skill[T](files: Mapping[str, T]) -> dict[str, dict[str, T]]:
    found: dict[str, dict[str, T]] = {}
    for path, content in files.items():
        found.setdefault(str(skill_of(path)), {})[path] = content
    return found


class UseSkillDraft(SkillCommand[None]):
    """Use a change to a skill that waited, on what is in use now. Only you do. It is held to the limits again."""

    command = "skills.use_draft"
    only_yours = True
    draft_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        if fence_of(session) is not None:
            raise NotForRunsError(self.command)
        view, files = await read_draft(session, self.draft_id)
        if view.kind is not DraftKind.SKILL:
            raise BadDraftError(view.paths[0])
        rows, names = await read_rows(session), {str(skill_of(path)) for path in view.paths}
        for row in (rows[name] for name in sorted(names & rows.keys())):
            if row.problem is not None:
                raise EditWaitsError(row.name, row.problem)
        now = {name: content_of(rows.get(name)) for name in sorted(names)}
        repo = skill_files(session).repo
        held = {path: said.encode() for name in now for path, said in now[name].files(name).items() if said is not None}
        wanted = await in_files(lambda: on_what_is_in_use(repo, files, held))
        texts = {path: None if each is None else each.decode() for path, each in wanted.items()}
        contents = {name: now[name].with_files(of) for name, of in _by_skill(texts).items()}
        # The one that stays, when others become part of it
        name = max(contents, key=lambda each: contents[each].text is not None)
        content, gone = contents.pop(name), sorted(contents)
        summary = f"Used the change to the skill {name}"
        if gone:
            await write_merged(session, name, content, gone, f"{summary}, with {', '.join(gone)} in it")
        else:
            release = written.shipped().get(name) if view.of_release else None
            await write(session, name, content, summary, **(as_shipped(release) if release is not None else {}))
        await remove_draft(session, self.draft_id)
        return Done(summary, None, (await read_rows(session))[name].space_id if content.text is not None else None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        draft = KeepDraft(
            kind=DraftKind.SKILL,
            files=EXAMPLE.files("minutes"),
            why="You take notes in meetings",
            different="I'd write minutes the same way each time",
            before="Nothing",
            after="Decided: the blue one",
        )
        return cls(draft_id=(await execute(session, draft, actor=Actor.JESS)).value.id)
