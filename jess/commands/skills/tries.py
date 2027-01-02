"""
What became of Jess's own fixes of a skill (D198): how many in a row didn't help, and what you said no to.

- In a row: each version in use that a fix made, back to the one before them all, as long as no run on one went well.
- Three that didn't help: no fourth, and a card asks (`not_mended`). Its two versions are left alone from then on, also
  once you answered, until the skill changes.
- A no: undoing a fix, or dropping any change that waited. The same text isn't written again, and what went wrong before
  that undo calls for no other fix.
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import ColumnElement, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.decisions.views import DecisionState
from jess.commands.library.drafts import DraftKind, DropDraft
from jess.commands.runs.parking import goes_on
from jess.commands.runs.registry import RunResult
from jess.commands.skills.recorded import content_of
from jess.db.library_models import LibraryChange, LibraryDraftFile
from jess.db.models import Change, ChangeSet, Decision
from jess.db.skill_models import SkillRow, SkillUse
from jess.db.time_models import Run
from jess.skills.written import text_path

NOT_MENDED = "skills.not_mended"
MOST = 3


@dataclass(frozen=True)
class InARow:
    fixes: int = 0
    # The version before them all, and its text
    before: str | None = None
    was: str | None = None


async def fixes_in_a_row(session: AsyncSession, row: SkillRow) -> InARow:
    """Those that made the version in use and didn't help. What Jess learned meanwhile is no end of them."""
    query = select(LibraryChange).where(
        LibraryChange.kind == DraftKind.SKILL.value,
        LibraryChange.names.contains([row.name]),
        LibraryChange.source.in_(["fix", "look_back"]),
        LibraryChange.digest.is_not(None),
    )
    made = {each.digest: each for each in (await session.execute(query.order_by(LibraryChange.id))).scalars()}
    found, version = InARow(), content_of(row).digest
    while (change := made.pop(version, None)) is not None and not await _went_well(session, row.name, version):
        version = str(change.made_on)
        if change.source == "fix":
            found = InARow(found.fixes + 1, version, change.was)
    return found


async def _went_well(session: AsyncSession, name: str, version: str) -> bool:
    query = (
        select(SkillUse.run_id)
        .join(Run, Run.id == SkillUse.run_id)
        .where(SkillUse.skill == name, SkillUse.digest == version)
        .where(SkillUse.corrected.is_(None), SkillUse.retry.is_(False), Run.status == "finished")
        .where(Run.result != RunResult.FAILED, not_(goes_on()))
    )
    return (await session.execute(query.limit(1))).first() is not None


async def is_left_alone(session: AsyncSession, row: SkillRow, *, answered: bool = False) -> bool:
    """The card about this version was raised: no more fixes of it. `answered`: and you said what to do."""
    version = content_of(row).digest
    query = select(Decision.id).where(
        Decision.kind == NOT_MENDED,
        Decision.about["skill"].as_string() == row.name,
        or_(Decision.about["now"].as_string() == version, Decision.about["before"].as_string() == version),
    )
    if answered:
        query = query.where(Decision.state == DecisionState.ANSWERED)
    return (await session.execute(query.limit(1))).first() is not None


async def last_undone(session: AsyncSession, name: str) -> UUID | None:
    """The undo of the last fix of it you took back: runs before it call for no other."""
    undo = aliased(ChangeSet)
    query = select(undo.id).join(Change, Change.change_set_id == undo.undoes).where(*_fixes_of(name))
    return (await session.execute(query.order_by(undo.id.desc()).limit(1))).scalar_one_or_none()


def _fixes_of(name: str) -> tuple[ColumnElement[bool], ...]:
    return (
        Change.table_name == LibraryChange.__tablename__,
        Change.before.is_(None),
        Change.after["source"].as_string() == "fix",
        Change.after["names"].contains([name]),
    )


@dataclass(frozen=True)
class SaidNo:
    # The versions a fix you undid made, and the texts of what you dropped
    digests: frozenset[str]
    texts: frozenset[str]
    # What each undone fix said would be different, when nobody else's words shaped it
    different: tuple[str, ...]

    def has(self, digest: str, text: str) -> bool:
        return digest in self.digests or text in self.texts


async def said_no_to(session: AsyncSession, name: str) -> SaidNo:
    undo = aliased(ChangeSet)
    fixes = select(Change.after).join(undo, undo.undoes == Change.change_set_id).where(*_fixes_of(name))
    undone = [after for after in (await session.execute(fixes.order_by(Change.id))).scalars() if after]
    dropped = (
        select(Change.before["content"].as_string())
        .join(ChangeSet, ChangeSet.id == Change.change_set_id)
        .where(Change.table_name == LibraryDraftFile.__tablename__, Change.after.is_(None))
        .where(Change.before["path"].as_string() == text_path(name), ChangeSet.command == DropDraft.command)
    )
    return SaidNo(
        digests=frozenset(str(each["digest"]) for each in undone),
        texts=frozenset(text for text in (await session.execute(dropped)).scalars() if text),
        different=tuple(each["different"] for each in undone if not each["from_outside"]),
    )
