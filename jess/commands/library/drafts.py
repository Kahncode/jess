"""
Changes that wait (tech §4.6), to scripts and skills alike: kept apart from what is in use until you say yes, or no.

What a run learned from someone else's words is always one. What each holds is in its rows, never in `skills/`.
"""

import re
from collections.abc import Mapping
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID, uuid7

from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.in_runs import run_at_work
from jess.commands.layer import Actor, Command, CommandError, Done, NotForRunsError, NotFoundError, execute
from jess.commands.library.recorded import LibraryCommand, limit, record_check, settle, write_files
from jess.commands.spaces import SpaceNotFoundError
from jess.db.fencing import fence_of
from jess.db.library_models import LibraryDraft, LibraryDraftFile, LibraryFile
from jess.db.models import Space
from jess.db.user import require_user
from jess.library.checks import Described
from jess.library.tree import digest_of, is_module, is_test

# A skill's files, by their paths in `skills/`
_SKILL_FILE = re.compile(r"prose/[a-z0-9][a-z0-9-]{0,63}(/[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}){1,4}")
_NAMED_AT_MOST = 3


class DraftKind(StrEnum):
    """Stored: never rename one."""

    SCRIPT = "script"
    SKILL = "skill"


class DraftNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such change waits: it was used or dropped")


class BadDraftError(CommandError):
    status = 422
    code = "bad_draft"

    def __init__(self, path: str) -> None:
        super().__init__(f"A change of this kind can't be to {path!r}")


class SkillDraftError(CommandError):
    """Skills have no version in use, so a change to one waits, and can be dropped."""

    code = "skills_not_in_use"

    def __init__(self) -> None:
        super().__init__("Skills aren't in use yet: this change to one goes on waiting")


class DraftView(BaseModel):
    id: UUID
    kind: DraftKind
    paths: list[str]
    why: str
    # In plain words, with one example
    different: str
    before: str
    after: str
    # Jess had read someone else's words when it wrote this
    from_outside: bool
    space_id: UUID | None
    created_at: datetime


def _plain(text: str) -> str:
    if "\0" in text:
        msg = "text without a NUL"
        raise ValueError(msg)
    return text


def _said(most: int) -> object:
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=most)


Content = Annotated[str, StringConstraints(max_length=100_000), AfterValidator(_plain)]
Why = Annotated[str, _said(500), AfterValidator(_plain)]
Different = Annotated[str, _said(1_000), AfterValidator(_plain)]
Example = Annotated[str, _said(4_000), AfterValidator(_plain)]


async def list_drafts(session: AsyncSession) -> list[DraftView]:
    """Those that wait, oldest first."""
    drafts = (await session.execute(select(LibraryDraft).order_by(LibraryDraft.id))).scalars().all()
    query = select(LibraryDraftFile.draft_id, LibraryDraftFile.path).order_by(LibraryDraftFile.path)
    paths: dict[UUID, list[str]] = {each.id: [] for each in drafts}
    for draft_id, path in (await session.execute(query)).all():
        paths[draft_id].append(path)
    return [_view(each, paths[each.id]) for each in drafts]


async def read_draft(session: AsyncSession, draft_id: UUID) -> tuple[DraftView, list[LibraryDraftFile]]:
    """The draft, and what each of its files would hold."""
    draft = (await session.execute(select(LibraryDraft).where(LibraryDraft.id == draft_id))).scalar_one_or_none()
    if draft is None:
        raise DraftNotFoundError
    query = select(LibraryDraftFile).where(LibraryDraftFile.draft_id == draft_id).order_by(LibraryDraftFile.path)
    files = list((await session.execute(query)).scalars())
    return _view(draft, [each.path for each in files]), files


def _view(draft: LibraryDraft, paths: list[str]) -> DraftView:
    fields = DraftView.model_fields.keys() - {"paths"}
    return DraftView.model_validate({name: getattr(draft, name) for name in fields} | {"paths": paths})


def named(paths: list[str]) -> str:
    """What a change is about, as its summary says it: a script or a skill, by its name."""
    names = dict.fromkeys(
        path.split("/")[1] if path.startswith("prose/") else path.rpartition("/")[2].removesuffix(".py")
        for path in paths
        if not is_test(path)
    )
    said = list(names) or [path.rpartition("/")[2] for path in paths]
    more = len(said) - _NAMED_AT_MOST
    return ", ".join(said[:_NAMED_AT_MOST]) + (f" and {more} more" if more > 0 else "")


async def _remove(session: AsyncSession, draft_id: UUID) -> None:
    await session.execute(delete(LibraryDraftFile).where(LibraryDraftFile.draft_id == draft_id))
    await session.execute(delete(LibraryDraft).where(LibraryDraft.id == draft_id))


class KeepDraft(LibraryCommand[DraftView]):
    """
    Keep a change that waits for you. Nothing in use changes.

    Whether it comes from outside is read from the run that keeps it, and what it was made on from what is in use.
    """

    command = "library.keep_draft"
    kind: DraftKind
    # By their paths in `skills/`: what each would hold. None: it would go
    files: Annotated[dict[str, Content | None], Field(min_length=1, max_length=20)]
    why: Why
    different: Different
    before: Example
    after: Example
    space_id: UUID | None = None

    async def apply(self, session: AsyncSession) -> Done[DraftView]:
        for path in self.files:
            if not (is_module(path) if self.kind is DraftKind.SCRIPT else _SKILL_FILE.fullmatch(path)):
                raise BadDraftError(path)
        if self.space_id is not None and await session.get(Space, self.space_id) is None:
            raise SpaceNotFoundError
        run, user_id, draft_id = await run_at_work(session), await require_user(session), uuid7()
        in_use = select(LibraryFile.path, LibraryFile.in_use).where(LibraryFile.path.in_(self.files))
        versions = {path: version for path, version in (await session.execute(in_use)).all()}  # noqa: C416 - typed rows
        said = self.model_dump(include={"why", "different", "before", "after", "space_id"})
        about = {"kind": self.kind.value, "from_outside": run is not None and run.tainted}
        about["run_id"] = None if run is None else run.id
        await session.execute(insert(LibraryDraft).values(id=draft_id, user_id=user_id, **said, **about))
        rows = [
            {"id": uuid7(), "user_id": user_id, "draft_id": draft_id, "path": path}
            | {"made_on": versions.get(path), "content": content}
            for path, content in self.files.items()
        ]
        await session.execute(insert(LibraryDraftFile), rows)
        view, _ = await read_draft(session, draft_id)
        return Done(f"Kept a change to {named(view.paths)} for you to look at", view, self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        # The library starts with its first command, apart from it
        await settle(session)
        name = f"library/scripts/example_{uuid7().hex}"
        return cls(
            kind=DraftKind.SCRIPT,
            files={f"{name}.py": '"""Says hello."""\n', f"{name}_test.py": '"""Its tests."""\n'},
            why="You greet people often",
            different="It says hello",
            before="Nothing",
            after="Hello",
        )


class DropDraft(Command[None]):
    """Drop a change that waits: what is in use stays."""

    command = "library.drop_draft"
    draft_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        view, _ = await read_draft(session, self.draft_id)
        await _remove(session, self.draft_id)
        return Done(f"Dropped the change to {named(view.paths)}", None, view.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        draft = await execute(session, await KeepDraft.example(session), actor=Actor.JESS)
        return cls(draft_id=draft.value.id)


class UseDraft(LibraryCommand[None]):
    """
    Use a change that waited, as `jess.commands.library.using_drafts` checked it, on what is in use now.

    Only you do, and `write_files` refuses it unless the library it makes passed its checks.
    """

    command = "library.use_draft"
    only_yours = True
    draft_id: UUID
    # What the checks took, which may be tidier than the draft, and with the packages it needs
    files: dict[str, str | None]
    scripts: Mapping[str, Described] = {}

    async def apply(self, session: AsyncSession) -> Done[None]:
        if fence_of(session) is not None:
            raise NotForRunsError(self.command)
        view, _ = await read_draft(session, self.draft_id)
        if view.kind is DraftKind.SKILL:
            raise SkillDraftError
        summary = f"Used the change to {named(view.paths)}"
        files = {path: None if text is None else text.encode() for path, text in self.files.items()}
        await write_files(session, files, self.scripts, summary)
        await limit(session, view.paths, view.space_id)
        await _remove(session, self.draft_id)
        return Done(summary, None, view.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        library, wanted = await settle(session), await KeepDraft.example(session)
        draft = await execute(session, wanted, actor=Actor.JESS)
        written = {path: (text or "").encode() for path, text in wanted.files.items()}
        await record_check(session, digest_of(library.in_use | written), passed=True)
        return cls(draft_id=draft.value.id, files=dict(wanted.files))
