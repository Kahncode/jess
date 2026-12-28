"""
Which pages only Jess wrote (features §16, D172): a page with a line of yours is never merged nor changed by itself.

A line is yours once a change set of yours put it there: a page you saved, a fact you gave or confirmed, an edit by
hand, a page you brought back with Undo. One nobody is known to have written is taken as yours.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.marks import places
from jess.commands.brain.page import FACTS, HISTORY, LINKS, Page
from jess.commands.brain.pages import RenamePage
from jess.commands.brain.paths import CORE_FACTS, kind_of
from jess.commands.brain.recorded import brain_files, in_files
from jess.commands.layer import Actor
from jess.db.brain_models import BrainPage
from jess.db.change_models import Change, ChangeSet

# The headings code writes on any page, whoever asked for it
_HEADINGS = frozenset(f"## {name}" for name in (FACTS, LINKS, HISTORY))


async def only_jess_wrote(session: AsyncSession, pages: Mapping[str, bytes]) -> set[str]:
    """Those of these pages Jess may change by itself: not the core facts, nor one with parts marked for Jess."""
    candidates = {path: Page.read(content) for path, content in pages.items() if path != CORE_FACTS}
    candidates = {path: page for path, page in candidates.items() if not places(page)}
    query = select(BrainPage.id, BrainPage.path).where(BrainPage.path.in_(candidates))
    ids = {page_id: path for page_id, path in await session.execute(query)}  # noqa: C416 - typed rows
    steps = await _steps(session, ids)
    versions = {version for each in steps.values() for step in each for version in step[2:] if version}
    files = brain_files(session)
    held = await in_files(lambda: files.repo.contents(sorted(versions)))
    return {
        path
        for page_id, path in ids.items()
        if _lines(candidates[path], frame := _frame(page_id, path)) <= _jess_lines(steps[page_id], held, frame)
    }


def _frame(page_id: UUID, path: str) -> frozenset[str]:
    """The frontmatter code itself writes on this page. The same words with another value, or in its text, are a line."""
    return frozenset(("---", f"type: {kind_of(path)}", f"jess_id: {page_id}"))


type _Step = tuple[bool, bool, str | None, str | None]


async def _steps(session: AsyncSession, ids: Iterable[UUID]) -> dict[UUID, list[_Step]]:
    """What each change set did to each page: whether it is yours, whether it only renamed one, and the two versions."""
    query = (
        select(Change.row_id, ChangeSet.actor, ChangeSet.command, Change.before, Change.after)
        .join(ChangeSet, ChangeSet.id == Change.change_set_id)
        .where(Change.table_name == BrainPage.__tablename__, Change.row_id.in_(list(ids)))
        .order_by(Change.id)
    )
    steps: dict[UUID, list[_Step]] = defaultdict(list)
    for page_id, actor, command, before, after in (await session.execute(query)).all():
        was, now = (before or {}).get("version"), (after or {}).get("version")
        if now is not None:
            steps[page_id].append((actor == Actor.YOU, command == RenamePage.command, was, now))
    return steps


def _jess_lines(steps: Iterable[_Step], held: Mapping[str, bytes], frame: frozenset[str]) -> set[str]:
    """The lines Jess put on the page, but those you put there too, before or after."""
    jess: set[str] = set()
    yours: set[str] = set()
    for by_you, renamed, was, now in steps:
        # A version no commit has any more says nothing, so the lines it brought are nobody's
        if now not in held or (was is not None and was not in held):
            continue
        before, after = (Page.read(held[each] if each else b"") for each in (was, now))
        if by_you and renamed and len(before.lines) == len(after.lines):
            # Another page got a new name: the links to it followed, in lines whose words you didn't write
            both = zip(before.lines, after.lines, strict=True)
            jess |= {b.strip() for a, b in both if a != b and a.strip() in jess - yours}
            continue
        (yours if by_you else jess).update(_lines(after, frame) - _lines(before, frame))
    return jess - yours


def _lines(page: Page, frame: frozenset[str]) -> set[str]:
    """Its lines, but those code writes: `frame`, in the frontmatter alone, and the headings of its sections."""
    top = {line.strip() for line in page.lines[: page.body]} - frame
    text = {line.strip() for line in page.lines[page.body :]} - _HEADINGS
    return (top | text) - {""}
