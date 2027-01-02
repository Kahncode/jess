"""
Changes that wait (tech §4.6), to scripts and skills alike: kept apart from what is in use until you say yes, or no.

What a run learned from someone else's words is always one. What each holds is in its rows, never in `skills/`.
"""

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID, uuid7

from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.in_runs import run_at_work
from jess.commands.layer import Actor, Command, CommandError, Done, NotForRunsError, NotFoundError, execute
from jess.commands.library.decided import limit, refuse_locked
from jess.commands.library.recorded import LibraryCommand, record_check, settle, write_files
from jess.commands.spaces import SpaceNotFoundError
from jess.data_repo import blob_id
from jess.db.fencing import fence_of
from jess.db.library_models import LibraryDraft, LibraryDraftFile, LibraryFile
from jess.db.models import Space
from jess.db.user import require_user
from jess.library.checks import Described
from jess.library.naming import named, names_of
from jess.library.plain import in_plain_words
from jess.library.tree import digest_of, is_module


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


class DraftView(BaseModel):
    id: UUID
    kind: DraftKind
    paths: list[str]
    # The scripts, or the skill, it changes. Empty: only what scripts share
    names: list[str]
    why: str
    # In plain words, with one example
    different: str
    before: str
    after: str
    # Jess had read someone else's words when it wrote this
    from_outside: bool
    space_id: UUID | None
    # A release's changes to a skill of Jess's own that you changed, put together with yours
    of_release: bool
    # A fix of a skill that kept going wrong
    of_fix: bool
    created_at: datetime


@dataclass(frozen=True)
class Said:
    """What is said of a change that waits: why, what would be different, and an example of it."""

    why: str
    different: str
    before: str
    after: str


def plain_text(text: str) -> str:
    if "\0" in text:
        msg = "text without a NUL"
        raise ValueError(msg)
    return text


def _said(most: int) -> object:
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=most)


Content = Annotated[str, StringConstraints(max_length=100_000), AfterValidator(plain_text)]
# What a card says is in plain words, whatever wrote it: nobody is asked about code
Why = Annotated[str, _said(500), AfterValidator(plain_text), AfterValidator(in_plain_words)]
Different = Annotated[str, _said(1_000), AfterValidator(plain_text), AfterValidator(in_plain_words)]
Example = Annotated[str, _said(4_000), AfterValidator(plain_text), AfterValidator(in_plain_words)]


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
    fields = DraftView.model_fields.keys() - {"paths", "names", "of_release"}
    said = {name: getattr(draft, name) for name in fields}
    said |= {"paths": paths, "names": names_of(paths), "of_release": draft.release is not None}
    return DraftView.model_validate(said)


async def remove_draft(session: AsyncSession, draft_id: UUID) -> None:
    await session.execute(delete(LibraryDraftFile).where(LibraryDraftFile.draft_id == draft_id))
    await session.execute(delete(LibraryDraft).where(LibraryDraft.id == draft_id))


async def keep_draft_rows(  # noqa: PLR0913 - a draft's columns
    session: AsyncSession,
    kind: DraftKind,
    files: Mapping[str, str | None],
    said: Said,
    *,
    space_id: UUID | None = None,
    release: str | None = None,
    of_fix: bool = False,
) -> UUID:
    """
    Its rows. Whether it comes from outside is read from the run that keeps it, and what it was made on from what is in use.

    `release`: the skill and the versions that code put together for you, once.
    """
    run, user_id, draft_id = await run_at_work(session), await require_user(session), uuid7()
    if release is not None:
        run = None  # met on the way of a run, and none of its words
    versions = await _in_use(session, kind, files)
    about = {"kind": kind.value, "from_outside": run is not None and run.tainted, "space_id": space_id}
    about |= {"run_id": None if run is None else run.id, "release": release, "of_fix": of_fix}
    await session.execute(insert(LibraryDraft).values(id=draft_id, user_id=user_id, **asdict(said), **about))
    rows = [
        {"id": uuid7(), "user_id": user_id, "draft_id": draft_id, "path": path}
        | {"made_on": versions.get(path), "content": content}
        for path, content in files.items()
    ]
    await session.execute(insert(LibraryDraftFile), rows)
    return draft_id


async def _in_use(session: AsyncSession, kind: DraftKind, paths: Mapping[str, object]) -> dict[str, str | None]:
    """The version of each that is in use now, by the id git gives it."""
    if kind is DraftKind.SCRIPT:
        query = select(LibraryFile.path, LibraryFile.in_use).where(LibraryFile.path.in_(paths))
        return {path: version for path, version in (await session.execute(query)).all()}  # noqa: C416 - typed rows
    from jess.commands.skills.recorded import content_of, read_rows  # noqa: PLC0415 - skills use these drafts

    rows = await read_rows(session)
    held = {path: each for name, row in rows.items() for path, each in content_of(row).files(name).items()}
    return {path: None if held.get(path) is None else blob_id(str(held[path]).encode()) for path in paths}


async def _settle(session: AsyncSession, kind: DraftKind) -> None:
    """What you changed by hand is recorded first, as your own change."""
    if kind is DraftKind.SCRIPT:
        await settle(session)
        return
    from jess.commands.skills import recorded as skills  # noqa: PLC0415 - as above

    await skills.settle(session)


class KeepDraft(LibraryCommand[DraftView]):
    """Keep a change that waits for you. Nothing in use changes."""

    command = "library.keep_draft"
    kind: DraftKind
    # By their paths in `skills/`: what each would hold. None: it would go
    files: Annotated[dict[str, Content | None], Field(min_length=1, max_length=20)]
    why: Why
    different: Different
    before: Example
    after: Example
    space_id: UUID | None = None
    of_fix: bool = False

    async def prepare(self, session: AsyncSession) -> None:
        await _settle(session, self.kind)

    async def apply(self, session: AsyncSession) -> Done[DraftView]:
        if self.kind is DraftKind.SKILL:
            from jess.commands.skills.writing import check_draft  # noqa: PLC0415 - as above

            await check_draft(session, self.files)
        elif bad := [path for path in self.files if not is_module(path)]:
            raise BadDraftError(bad[0])
        else:
            await refuse_locked(session, self.files)
        if self.space_id is not None and await session.get(Space, self.space_id) is None:
            raise SpaceNotFoundError
        said = Said(self.why, self.different, self.before, self.after)
        draft_id = await keep_draft_rows(
            session, self.kind, self.files, said, space_id=self.space_id, of_fix=self.of_fix
        )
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
        if view.of_release:
            from jess.commands.skills.shipping import settled_with_release  # noqa: PLC0415 - as above

            await settled_with_release(session, self.draft_id)
        await remove_draft(session, self.draft_id)
        return Done(f"Dropped the change to {named(view.paths)}", None, view.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        draft = await execute(session, await KeepDraft.example(session), actor=Actor.JESS)
        return cls(draft_id=draft.value.id)


class UseDraft(LibraryCommand[None]):
    """
    Use a change to scripts that waited, as `jess.commands.library.using_drafts` checked it, on what is in use now.

    Only you do, and `write_files` refuses it unless the library it makes passed its checks.
    """

    command = "library.use_draft"
    only_yours = True
    draft_id: UUID
    # What the checks took, which may be tidier than the draft, and with the packages it needs
    files: dict[str, str | None]
    scripts: Mapping[str, Described] = {}

    async def apply(self, session: AsyncSession) -> Done[None]:
        from jess.commands.library.own_changes import note_own_change, of_draft  # noqa: PLC0415 - it says what they do

        if fence_of(session) is not None:
            raise NotForRunsError(self.command)
        view, _ = await read_draft(session, self.draft_id)
        if view.kind is not DraftKind.SCRIPT:
            raise BadDraftError(view.paths[0])
        summary = f"Used the change to {named(view.paths)}"
        files = {path: None if text is None else text.encode() for path, text in self.files.items()}
        await write_files(session, files, self.scripts, summary)
        await limit(session, view.paths, view.space_id)
        there = [path for path in view.paths if self.files.get(path, "") is not None]
        await note_own_change(session, view.kind, names_of(there), of_draft(view))
        await remove_draft(session, self.draft_id)
        return Done(summary, None, view.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        library, wanted = await settle(session), await KeepDraft.example(session)
        draft = await execute(session, wanted, actor=Actor.JESS)
        written = {path: (text or "").encode() for path, text in wanted.files.items()}
        await record_check(session, digest_of(library.in_use | written), passed=True)
        return cls(draft_id=draft.value.id, files=dict(wanted.files))
