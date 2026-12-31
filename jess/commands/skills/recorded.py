"""
The skills' files and the rows that record them, kept together as the script library's are (tech §4.6).

- `settle`: what you changed in the folder by hand is committed and recorded as yours, in use when it can be a skill;
  then what a new release brings is taken in (`shipping`).
- `write`: a change, in its row, its files and one commit, `skill: …`.
- `put_back`: the files follow the rows an undo restored.

One transaction at a time changes them: each holds their lock until it ends.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid7

from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.files import changing
from jess.commands.changes import RecordedChange
from jess.commands.decisions.views import database_now
from jess.commands.layer import Actor, ChangeSetRow, recording
from jess.commands.library.files import in_files
from jess.commands.refused import NotFoundError
from jess.commands.skills.files import SkillFiles, in_folder, skill_files
from jess.db.models import Space
from jess.db.pause import refuse_while_read_only
from jess.db.skill_models import SkillRow
from jess.db.user import require_user
from jess.skills.written import BadSkillError, Content, Header, read_skill

OUTSIDE_EDIT = "outside edit"


class NoSuchSkillError(NotFoundError):
    def __init__(self, name: str) -> None:
        super().__init__(f"There is no skill named {name[:64]}: skills_find finds what there is")


@dataclass(frozen=True)
class Skills:
    """As they are in this transaction, whose they are from now on."""

    rows: dict[str, SkillRow]
    folder: dict[str, Content]

    def in_use(self, name: str) -> Content:
        return content_of(self.rows.get(name))

    def named(self, name: str) -> SkillRow:
        """One in use, or the one it became part of. `NoSuchSkillError` otherwise."""
        now = now_named(name, {each.name: each.merged_into for each in self.rows.values() if each.merged_into})
        if (row := self.rows.get(now)) is None or row.text is None:
            raise NoSuchSkillError(name)
        return row


def now_named(name: str, merged: Mapping[str, str]) -> str:
    """The skill that one is part of, however many times they became one. `merged`: what each became part of."""
    left = dict(merged)
    while name in left:
        name = left.pop(name)
    return name


def content_of(row: SkillRow | None) -> Content:
    return Content() if row is None else Content(row.text, row.example)


def shipped_of(row: SkillRow) -> Content:
    """The version of Jess's own it started from."""
    return Content(row.shipped_text, row.shipped_example)


async def settle(session: AsyncSession) -> Skills:
    from jess.commands.skills.shipping import take_in_release  # noqa: PLC0415 - it writes with this module

    await refuse_while_read_only(session)
    lock = text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))")
    await session.execute(lock, {"key": f"skills:{await require_user(session)}"})
    files = skill_files(session)
    skills = Skills(await read_rows(session), await in_folder(files))
    edited = [name for name in sorted(skills.rows.keys() | skills.folder.keys()) if _is_edited(skills, name)]
    if edited:
        async with recording(session, ChangeSetRow(Actor.YOU, _said(edited), of_run=False)):
            for name in edited:
                await _note_edit(session, name, skills.folder.get(name, Content()))
            await in_files(lambda: _commit(files, edited, skills.folder))
        skills = Skills(await read_rows(session), skills.folder)
    if await take_in_release(session, skills):
        return Skills(await read_rows(session), await in_folder(files))
    return skills


def _said(edited: Sequence[str]) -> str:
    more = f" and {len(edited) - 3} more" if len(edited) > 3 else ""  # noqa: PLR2004 - the first three are named
    return f"Changed the skills by hand: {', '.join(edited[:3])}{more}"


def _is_edited(skills: Skills, name: str) -> bool:
    row, now = skills.rows.get(name), skills.folder.get(name, Content())
    if row is None:
        return True
    if now == content_of(row):
        # Mended, or put back as it was
        return row.problem is not None
    return row.seen != now.digest


async def _note_edit(session: AsyncSession, name: str, now: Content) -> None:
    """In use when it can be. Otherwise the version before is, with why."""
    row = (await read_rows(session)).get(name)
    if now == Content():
        await remove_row(session, name)
        return
    try:
        await write_row(session, name, now)
    except BadSkillError as error:
        problem = _problem(now, error)
        await save(session, name, problem if row else problem | {"changed_at": await database_now(session)})


def _problem(now: Content, error: BadSkillError) -> dict[str, str]:
    return {"problem": "; ".join(error.problems)[:2_000].replace("\0", ""), "seen": now.digest}


async def keep_aside(session: AsyncSession, name: str, now: Content, error: BadSkillError, summary: str) -> None:
    """Your change to one there is, which can't be used: it is in the folder, and the version before is in use."""
    await save(session, name, _problem(now, error))
    await _write_files(session, {name: now}, summary)


def _commit(files: SkillFiles, edited: Sequence[str], folder: Mapping[str, Content]) -> None:
    there = {
        path for name in edited for path, each in folder.get(name, Content()).files(name).items() if each is not None
    }
    # git has nothing to do with a path it never had and that isn't there
    known = there | files.repo.committed(files.area).keys()
    if within := [path for name in edited for path in Content().files(name) if path in known]:
        files.repo.commit(files.area, OUTSIDE_EDIT, within=within)


async def read_rows(session: AsyncSession) -> dict[str, SkillRow]:
    query = select(SkillRow).order_by(SkillRow.name).execution_options(populate_existing=True)
    return {row.name: row for row in (await session.execute(query)).scalars()}


async def save(session: AsyncSession, name: str, values: Mapping[str, Any]) -> None:
    changed = update(SkillRow).where(SkillRow.name == name).values(**values).returning(SkillRow.id)
    if (await session.execute(changed)).first() is None:
        new = {"id": uuid7(), "user_id": await require_user(session), "name": name, **values}
        await session.execute(insert(SkillRow).values(new))


async def write_row(session: AsyncSession, name: str, content: Content, **more: Any) -> None:  # noqa: ANN401
    """In use from now on. `BadSkillError` when it can't be one, or names a space there isn't."""
    said = read_skill(name, content)
    row = (await read_rows(session)).get(name)
    values = {
        "text": content.text,
        "example": content.example,
        "description": said.description,
        "scripts": said.scripts,
        "space_id": await _space(session, name, said, row),
        "problem": None,
        "seen": None,
        "merged_into": None,
        "changed_at": await database_now(session),
    }
    await save(session, name, values | more)


async def _space(session: AsyncSession, name: str, said: Header, row: SkillRow | None) -> UUID | None:
    """By its name, or as it is while the skill names the same one, which you may have renamed since."""
    if said.space is None:
        return None
    named_before = row is not None and row.text is not None and read_skill(name, content_of(row)).space == said.space
    if row is not None and named_before and row.space_id is not None:
        return row.space_id
    query = select(Space.id).where(func.lower(Space.name) == said.space.strip().lower())
    if (found := (await session.execute(query)).scalar_one_or_none()) is None:
        raise BadSkillError([f"there is no space named {said.space[:60]}"])
    return found


async def remove_row(session: AsyncSession, name: str, *, merged_into: str | None = None) -> None:
    """One of Jess's own leaves its row, so that no release brings it back, and so does one that became part of another."""
    row = (await read_rows(session)).get(name)
    if row is None or (row.shipped_text is None and merged_into is None):
        await session.execute(delete(SkillRow).where(SkillRow.name == name))
        return
    gone = dict.fromkeys(("text", "example", "description", "space_id", "problem", "seen"))
    await save(
        session, name, gone | {"scripts": [], "merged_into": merged_into, "changed_at": await database_now(session)}
    )


async def write(session: AsyncSession, name: str, content: Content, summary: str, **more: Any) -> None:  # noqa: ANN401
    """The skill from now on, in its row, its files and one commit. No text: it goes."""
    if content.text is None:
        await remove_row(session, name)
    else:
        await write_row(session, name, content, **more)
    await _write_files(session, {name: content}, summary)


async def write_merged(session: AsyncSession, name: str, content: Content, gone: Sequence[str], summary: str) -> None:
    """The skill from now on, with those that became part of it: whoever reads one of them reads this one. One commit."""
    await write_row(session, name, content)
    for each in gone:
        await remove_row(session, each, merged_into=name)
    await _write_files(session, {name: content} | dict.fromkeys(gone, Content()), summary)


async def _write_files(session: AsyncSession, contents: Mapping[str, Content], summary: str) -> None:
    files = skill_files(session)
    there = await in_files(files.pages)
    wanted = {
        path: None if said is None else said.encode()
        for name, content in contents.items()
        for path, said in content.files(name).items()
    }
    changes = {path: (there.get(path), each) for path, each in wanted.items() if there.get(path) != each}
    if changes:
        await in_files(changing(session, files, changes, summary))


def wrote(changes: Sequence[RecordedChange]) -> bool:
    return any(change.table_name == SkillRow.__tablename__ for change in changes)


async def put_back(session: AsyncSession, changes: Sequence[RecordedChange], summary: str) -> None:
    """After an undo restored the rows: each skill's files are again what its row has in use, in one commit."""
    mine = [change for change in changes if change.table_name == SkillRow.__tablename__]
    ids = {change.row_id for change in mine}
    rows = await read_rows(session)
    names = {str(said["name"]) for each in mine for said in (each.before, each.after) if said and "name" in said}
    names |= {name for name, row in rows.items() if row.id in ids}
    await _write_files(session, {name: content_of(rows.get(name)) for name in sorted(names)}, summary)
