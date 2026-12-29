"""
The skills that come with Jess (tech §4.6, D173): copied for use, and what a new release brings to them.

One you never changed is updated. One you changed is put together with the release's, and waits as a draft that says what
is new and what stays yours: until you use it, yours is used, and it is made again when you change yours meanwhile. One
you removed stays away.
"""

import asyncio
import hashlib

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, ChangeSetRow, recording
from jess.commands.library.drafts import DraftKind, Said, keep_draft_rows, remove_draft
from jess.commands.skills.recorded import Skills, content_of, shipped_of, write
from jess.db.library_models import LibraryDraft
from jess.db.skill_models import SkillRow
from jess.skills import written
from jess.skills.merging import together
from jess.skills.written import BadSkillError, Content, read_skill

_WHY = "This release of Jess has a new version of a skill you changed"


async def take_in_release(session: AsyncSession, skills: Skills) -> bool:
    """Whether anything changed. Nothing does twice."""
    changed = False
    for name, release in written.shipped().items():
        row = skills.rows.get(name)
        if row is not None and shipped_of(row) == release:
            continue
        if row is None:
            await _use(session, name, release, f"Added the skill {name}, which comes with Jess")
        elif row.shipped_text is None or row.text is None:
            # A skill of yours has that name, or you removed Jess's
            continue
        elif content_of(row) == shipped_of(row):
            if row.problem is not None:
                continue  # your change by hand waits in the folder: the update would write over it
            await _use(session, name, release, f"Updated the skill {name} with this release of Jess")
        elif not await _put_together(session, name, row, release):
            continue
        changed = True
    return changed


async def _use(session: AsyncSession, name: str, release: Content, summary: str) -> None:
    async with recording(session, ChangeSetRow(Actor.SYSTEM, summary, of_run=False)):
        await write(session, name, release, summary, **as_shipped(release))


def as_shipped(release: Content) -> dict[str, str | None]:
    return {"shipped_text": release.text, "shipped_example": release.example}


async def _put_together(session: AsyncSession, name: str, row: SkillRow, release: Content) -> bool:
    """A draft, once for each version of theirs and of yours. False: it waits already, or there is nothing to say."""
    yours = content_of(row)
    made_of = hashlib.sha256(f"{name}:{yours.digest}:{release.digest}".encode()).hexdigest()
    waiting = select(LibraryDraft).where(LibraryDraft.kind == DraftKind.SKILL, LibraryDraft.release.is_not(None))
    drafts = [
        each for each in (await session.execute(waiting)).scalars() if str(each.release).partition(":")[0] == name
    ]
    if any(each.release == f"{name}:{made_of}" for each in drafts):
        return False
    both = await asyncio.to_thread(together, shipped_of(row), yours, release)
    said = Said(_WHY, both.different, both.before, both.after)
    try:
        read_skill(name, both.content)
    except BadSkillError as error:
        await _keep_yours(session, name, row, release, str(error))
        return True
    if both.content.text == (yours.text or "").replace("\r\n", "\n") and both.content.example == yours.example:
        await _keep_yours(session, name, row, release, None)
        return True
    async with recording(
        session, ChangeSetRow(Actor.SYSTEM, f"Kept an update of the skill {name} for you to look at", of_run=False)
    ):
        for each in drafts:
            await remove_draft(session, each.id)
        made_on = yours.files(name)
        files = {path: each for path, each in both.content.files(name).items() if each != made_on[path]}
        await keep_draft_rows(session, DraftKind.SKILL, files, said, release=f"{name}:{made_of}")
    return True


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


async def settled_with_release(session: AsyncSession, name: str) -> None:
    """You used or dropped a release's changes to it: they aren't offered again."""
    row = (await session.execute(select(SkillRow).where(SkillRow.name == name))).scalar_one_or_none()
    if row is not None and row.shipped_text is not None and (release := written.shipped().get(name)) is not None:
        await write_shipped(session, row, release)
