"""
The skills that come with Jess (tech §4.6, D173): copied for use, and what a new release brings to them.

One you never changed is updated. One you changed is put together with the release's, and is in use at once. When both
changed the same lines, it waits as a draft that says what is new and what stays yours: until you use it, yours is used,
and it is made again when you change yours meanwhile. One you removed stays away, and what you undo of a release isn't
brought again.
"""

import asyncio
from collections.abc import Iterator, Sequence
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.changes import RecordedChange
from jess.commands.decisions.views import database_now
from jess.commands.layer import Actor, ChangeSetRow, recording
from jess.commands.library.drafts import DraftKind, Said, keep_draft_rows, remove_draft
from jess.commands.library.own_changes import InWords, Versions, note_own_change
from jess.commands.skills.recorded import Skills, content_of, save, shipped_of, write
from jess.db.library_models import LibraryDraft
from jess.db.skill_models import SkillRow
from jess.skills import written
from jess.skills.merging import together
from jess.skills.written import BadSkillError, Content, read_skill

_WHY = "This release of Jess has a new version of a skill you changed"


async def take_in_release(session: AsyncSession, skills: Skills) -> bool:
    """Whether anything changed. Nothing does twice."""
    waiting = await _waiting(session)
    offers = {name: _offer(name, row, release) for name, row, release in _changed_by_both(skills)}
    # Made of another version of yours or of the release, or there is nothing to put together any more
    stale = {offer: draft_id for offer, draft_id in waiting.items() if offer not in offers.values()}
    if stale:
        names = ", ".join(sorted({offer.partition(":")[0] for offer in stale}))
        summary = f"Took back a release's changes to {names}, made of versions that aren't the latest"
        async with recording(session, ChangeSetRow(Actor.SYSTEM, summary, of_run=False)):
            for draft_id in stale.values():
                await remove_draft(session, draft_id)
    changed = bool(stale)
    for name, release in written.shipped().items():
        row = skills.rows.get(name)
        if row is None:
            await _use(session, name, release, f"Added the skill {name}, which comes with Jess")
        elif row.locked or row.problem is not None:
            # Only you change one you locked, and a change by hand that isn't in use waits in the folder, where an
            # update would write over it: the release is taken in once you unlock it, or mend yours
            continue
        elif name in offers:
            if offers[name] in waiting:
                continue
            await _put_together(session, name, row, release)
        elif _is_as_shipped(row) and shipped_of(row) != release:
            await _use(session, name, release, f"Updated the skill {name} with this release of Jess")
        else:
            continue
        changed = True
    return changed


def _changed_by_both(skills: Skills) -> Iterator[tuple[str, SkillRow, Content]]:
    """Those of Jess's that you changed, and this release too. Not one you removed, nor one of yours with such a name."""
    for name, release in written.shipped().items():
        row = skills.rows.get(name)
        if row is None or row.shipped_text is None or row.text is None or row.locked:
            continue
        if not _is_as_shipped(row) and shipped_of(row) != release:
            yield name, row, release


def _is_as_shipped(row: SkillRow) -> bool:
    return row.shipped_text is not None and content_of(row) == shipped_of(row)


def _offer(name: str, row: SkillRow, release: Content) -> str:
    """What a draft was made of: once for each version of theirs and of yours."""
    return f"{name}:{release.digest}:{content_of(row).digest}"


async def _waiting(session: AsyncSession) -> dict[str, UUID]:
    query = select(LibraryDraft.release, LibraryDraft.id).where(
        LibraryDraft.kind == DraftKind.SKILL, LibraryDraft.release.is_not(None)
    )
    return {str(offer): draft_id for offer, draft_id in (await session.execute(query)).all()}


async def _use(session: AsyncSession, name: str, release: Content, summary: str) -> None:
    async with recording(session, ChangeSetRow(Actor.SYSTEM, summary, of_run=False)):
        await write(session, name, release, summary, **as_shipped(release))


def as_shipped(release: Content) -> dict[str, str | None]:
    return {"shipped_text": release.text, "shipped_example": release.example}


async def _put_together(session: AsyncSession, name: str, row: SkillRow, release: Content) -> None:
    """In use, or a draft when both changed the same lines. Neither when there is nothing to say."""
    yours = content_of(row)
    both = await asyncio.to_thread(together, shipped_of(row), yours, release)
    try:
        read_skill(name, both.content)
    except BadSkillError as error:
        await _keep_yours(session, name, row, release, str(error))
        return
    if both.content.text == (yours.text or "").replace("\r\n", "\n") and both.content.example == yours.example:
        await _keep_yours(session, name, row, release, None)
        return
    if not both.clash:
        summary = f"Put this release's version of the skill {name} together with yours"
        # Its words are of the two texts, less their lines of code
        said = InWords.model_construct(
            source="release",
            why=_WHY,
            different=both.different,
            before=both.before,
            after=both.after,
            from_outside=False,
        )
        async with recording(session, ChangeSetRow(Actor.SYSTEM, summary, of_run=False)):
            await write(session, name, both.content, summary, **as_shipped(release))
            versions = Versions(yours.digest, both.content.digest, yours.text)
            await note_own_change(session, DraftKind.SKILL, [name], said, versions)
        return
    said = Said(_WHY, both.different, both.before, both.after)
    made_on = yours.files(name)
    files = {path: each for path, each in both.content.files(name).items() if each != made_on[path]}
    summary = f"Kept an update of the skill {name} for you to look at"
    async with recording(session, ChangeSetRow(Actor.SYSTEM, summary, of_run=False)):
        await keep_draft_rows(session, DraftKind.SKILL, files, said, release=_offer(name, row, release))


async def _keep_yours(session: AsyncSession, name: str, row: SkillRow, release: Content, problem: str | None) -> None:
    """You have all of it already, or the two can't be one: yours is based on the release from now on."""
    summary = f"The skill {name} has what this release of Jess changes in it"
    if problem is not None:
        summary = f"Kept your version of the skill {name}: with this release's changes, {problem}"
    async with recording(session, ChangeSetRow(Actor.SYSTEM, summary, of_run=False)):
        await write_shipped(session, row, release)


async def write_shipped(session: AsyncSession, row: SkillRow, release: Content) -> None:
    """What the next release is compared with."""
    row.shipped_text, row.shipped_example = release.text, release.example
    await session.flush()


async def settled_with_release(session: AsyncSession, draft_id: UUID) -> None:
    """You drop a release's changes: they aren't offered again. Those of a release since then still are."""
    query = select(LibraryDraft.release).where(LibraryDraft.id == draft_id)
    await _set_aside(session, str((await session.execute(query)).scalar_one()))


async def _set_aside(session: AsyncSession, offer: str) -> None:
    name, digest, _ = offer.split(":")
    row = (await session.execute(select(SkillRow).where(SkillRow.name == name))).scalar_one_or_none()
    release = written.shipped().get(name)
    if row is not None and row.shipped_text is not None and release is not None and release.digest == digest:
        await write_shipped(session, row, release)


async def stays_undone(session: AsyncSession, changes: Sequence[RecordedChange]) -> None:
    """After an undo of what a release brought: that version isn't brought again. A later one still is."""
    for change in changes:
        after = change.after or {}
        if change.table_name == LibraryDraft.__tablename__ and change.before is None and after.get("release"):
            await _set_aside(session, after["release"])
        shipped = {name: after[name] for name in ("shipped_text", "shipped_example") if name in after}
        if change.table_name != SkillRow.__tablename__ or not shipped:
            continue
        if change.before is None:
            # Added: as one you removed
            await save(session, after["name"], shipped | {"changed_at": await database_now(session)})
        else:
            await session.execute(update(SkillRow).where(SkillRow.id == change.row_id).values(**shipped))
