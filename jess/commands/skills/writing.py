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
from jess.commands.library.decided import LockedError
from jess.commands.library.drafts import BadDraftError, DraftKind, KeepDraft, Why, read_draft, remove_draft
from jess.commands.library.own_changes import InWords, Versions, note_own_change, of_draft
from jess.commands.skills.drafted import by_skill, draft_as_used
from jess.commands.skills.recorded import NoSuchSkillError, content_of, read_rows, settle, write, write_merged
from jess.commands.skills.shipping import as_shipped
from jess.commands.skills.text import SkillText, rewritten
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


def refuse_locked(row: SkillRow | None) -> None:
    """For a change of Jess's: one you locked is only yours to change."""
    if row is not None and row.locked:
        raise LockedError([row.name])


class SkillCommand[T](Command[T]):
    """What you changed by hand is recorded first, as your own change."""

    async def prepare(self, session: AsyncSession) -> None:
        await settle(session)


async def note_skill_change(session: AsyncSession, name: str, said: InWords, was: Content, now: Content) -> None:
    """Its page shows it while there is one."""
    versions = Versions(was.digest, now.digest, was.text)
    await note_own_change(session, DraftKind.SKILL, [name] if now.text is not None else [], said, versions)


class WriteSkill(SkillCommand[None]):
    """The skill from now on. No text: it goes, with its example."""

    command = "skills.write"
    name: str
    text: str | None
    # Its `example.json`
    recorded: str | None = None
    why: Why
    # Of a change Jess makes by itself: what it says of it
    said: InWords | None = None

    async def apply(self, session: AsyncSession) -> Done[None]:
        run = await run_at_work(session)
        if run is not None and run.tainted:
            raise ClaimedChangeError
        content = Content(self.text, self.recorded) if self.text is not None else Content()
        rows = await read_rows(session)
        refuse_locked(rows.get(self.name))
        if content.text is None and content_of(rows.get(self.name)).text is None:
            raise NoSuchSkillError(self.name)
        verb = "Removed" if content.text is None else "Changed" if self.name in rows else "Wrote"
        summary = f"{verb} the skill {self.name}: {self.why}"
        if content != (was := content_of(rows.get(self.name))):
            await write(session, self.name, content, summary)
            if self.said is not None:
                await note_skill_change(session, self.name, self.said, was, content)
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


async def check_draft(session: AsyncSession, files: Mapping[str, str | None]) -> None:
    """A change to one skill, which could be used as it is. Those that go beside it become part of it."""
    if other := next((path for path in files if skill_of(path) is None), None):
        raise BadDraftError(other)
    rows = await read_rows(session)
    changed = {name: content_of(rows.get(name)).with_files(of) for name, of in by_skill(files).items()}
    for name in changed:
        refuse_locked(rows.get(name))
    stay = [name for name, content in changed.items() if content.text is not None]
    if len(changed) > 1 and len(stay) != 1:
        raise BadDraftError(max(files))
    for name in stay:
        read_skill(name, changed[name])


class UseSkillDraft(SkillCommand[None]):
    """Use a change to a skill that waited, on what is in use now. Only you do. It is held to the limits again."""

    command = "skills.use_draft"
    only_yours = True
    draft_id: UUID
    # What you made of it before using it. None: as it is
    text: SkillText | None = None

    async def apply(self, session: AsyncSession) -> Done[None]:
        if fence_of(session) is not None:
            raise NotForRunsError(self.command)
        view, files = await read_draft(session, self.draft_id)
        if view.kind is not DraftKind.SKILL:
            raise BadDraftError(view.paths[0])
        rows = await read_rows(session)
        for row in (rows[each] for each in sorted(view.names) if each in rows):
            if row.problem is not None:
                raise EditWaitsError(row.name, row.problem)
        used = await draft_as_used(session, view, files, rows)
        name, content, gone = used.name, used.content, used.gone
        was = content_of(rows.get(name))
        if self.text is not None:
            content = rewritten(name, rows.get(name), content, self.text)
        summary = f"Used the change to the skill {name}"
        if gone:
            await write_merged(session, name, content, gone, f"{summary}, with {', '.join(gone)} in it")
        else:
            release = written.shipped().get(name) if view.of_release else None
            await write(session, name, content, summary, **(as_shipped(release) if release is not None else {}))
        await note_skill_change(session, name, of_draft(view), was, content)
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
