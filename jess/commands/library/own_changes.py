"""
What Jess changed by itself in a skill or a script, in plain words (D198): written with the change, in its change set.

Activity shows it from the change set, so it stays there once undone. A page shows the last one still in use.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid7

from pydantic import BaseModel, ConfigDict
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.changes import RecordedChange, changed_since, read_changes
from jess.commands.library.drafts import Different, DraftKind, DraftView, Example, Why
from jess.db.library_models import LibraryChange
from jess.db.models import Change
from jess.db.user import require_user

type ChangeSource = Literal["fix", "look_back", "upkeep", "release", "draft"]


class InWords(BaseModel):
    """What a change of Jess's own says of itself: why, what is different, and an example of it."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    source: ChangeSource
    why: Why
    different: Different
    before: Example
    after: Example
    from_outside: bool = False


@dataclass(frozen=True)
class Versions:
    """Of a skill: what it was made on, whole, and what it made."""

    made_on: str
    digest: str
    was: str | None


class OwnChange(BaseModel):
    """One, as Activity says it."""

    kind: DraftKind
    # Each has a page in the Brain
    names: list[str]
    source: ChangeSource
    why: str
    different: str
    before: str
    after: str


class LastChange(OwnChange):
    """The last one of a page, and its undo."""

    change_set_id: UUID
    at: datetime
    # What it changed is as it left it, so Undo brings back what there was
    can_undo: bool
    # Undo brings back more than this page: all that was changed with it
    with_others: bool


async def note_own_change(
    session: AsyncSession, kind: DraftKind, names: Sequence[str], said: InWords, versions: Versions | None = None
) -> None:
    """In the change set of the change itself. `names`: those still there."""
    values: dict[str, Any] = said.model_dump() | {"kind": kind.value, "names": list(names)}
    if versions is not None:
        values |= {"made_on": versions.made_on, "digest": versions.digest, "was": versions.was}
    await session.execute(insert(LibraryChange).values(id=uuid7(), user_id=await require_user(session), **values))


def of_draft(view: DraftView) -> InWords:
    """One that waited, once you said yes."""
    source: ChangeSource = "fix" if view.of_fix else "release" if view.of_release else "draft"
    said = {name: getattr(view, name) for name in ("why", "different", "before", "after", "from_outside")}
    # Its words were held to their rules when it was kept
    return InWords.model_construct(source=source, **said)


def own_changes_in(changes: Sequence[RecordedChange]) -> list[OwnChange]:
    """What a change set says it changed, also once it was undone. An undo itself says nothing."""
    return [
        OwnChange.model_validate({name: each.after[name] for name in OwnChange.model_fields})
        for each in changes
        if each.table_name == LibraryChange.__tablename__ and each.before is None and each.after is not None
    ]


async def last_own_change(session: AsyncSession, kind: DraftKind, name: str) -> LastChange | None:
    query = (
        select(LibraryChange, Change.change_set_id)
        .join(Change, (Change.row_id == LibraryChange.id) & (Change.table_name == LibraryChange.__tablename__))
        .where(LibraryChange.kind == kind.value, LibraryChange.names.contains([name]))
        .order_by(LibraryChange.id.desc())
        .limit(1)
    )
    if (found := (await session.execute(query)).first()) is None:
        return None
    row, change_set_id = found
    changes = (await read_changes(session, [change_set_id])).get(change_set_id, [])
    all_of_it = own_changes_in(changes)
    return LastChange(
        **OwnChange.model_validate(row, from_attributes=True).model_dump(),
        change_set_id=change_set_id,
        at=row.created_at,
        can_undo=not await changed_since(session, changes),
        with_others=len(all_of_it) > 1,
    )
