"""
Using a change that waited (tech §4.6): put on the version in use now, checked again, then written, on your word.

A change made on an older version is made again on the new one by code: what the draft changed is added to what changed
since. Where both changed the same lines, it is said and the draft goes on waiting. No transaction is open meanwhile.
"""

import asyncio
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING
from uuid import UUID

from jess.commands.layer import Actor, CommandError, Executed, execute
from jess.commands.library import changing
from jess.commands.library.drafts import DraftKind, UseDraft, read_draft
from jess.commands.library.recorded import NotCheckedError
from jess.commands.library.services import ask_for_changed
from jess.data_repo import DataRepo, blob_id
from jess.db.database import data_root
from jess.db.library_models import LibraryDraftFile
from jess.library.bench import Bench
from jess.library.merging import merged
from jess.library.tree import Tree

if TYPE_CHECKING:
    # Skills use these drafts
    from jess.commands.skills.text import SkillText


class DraftOutdatedError(CommandError):
    """What it changes was changed since, in the same place: the draft stays, and nothing changed."""

    code = "draft_outdated"

    def __init__(self, path: str) -> None:
        super().__init__(f"{path} changed since, where this change does: it has to be written again")
        self.path = path

    def details(self) -> dict[str, str]:
        return {"path": self.path}


class NotASkillError(CommandError):
    status = 422
    code = "not_a_skill"

    def __init__(self) -> None:
        super().__init__("Only a change to a skill is edited before it is used")


async def use_draft(bench: Bench, draft_id: UUID, text: SkillText | None = None) -> Executed[None]:
    """
    Raises `ChecksFailedError` when it doesn't pass on what is in use now, and `DraftOutdatedError` when it can't be put there.

    `text`: what you made of a skill's before using it. The draft then waits as before, and what is in use stays. A skill has no code to check: it is held to its limits.
    """
    if await _is_skill(bench, draft_id):
        from jess.commands.skills.writing import UseSkillDraft  # noqa: PLC0415 - skills use these drafts

        async with bench.record.transaction() as session:
            return await execute(session, UseSkillDraft(draft_id=draft_id, text=text), actor=Actor.YOU)
    if text is not None:
        raise NotASkillError
    for left in reversed(range(changing.TRIES)):
        command = await _checked(bench, draft_id)
        try:
            async with bench.record.transaction() as session:
                used = await execute(session, command, actor=Actor.YOU)
                await ask_for_changed(session, command.files)
                return used
        except NotCheckedError:
            if not left:
                raise
    raise AssertionError  # the last try returns, or raises


async def _is_skill(bench: Bench, draft_id: UUID) -> bool:
    async with bench.record.transaction() as session:
        return (await read_draft(session, draft_id))[0].kind is DraftKind.SKILL


async def _checked(bench: Bench, draft_id: UUID) -> UseDraft:
    async with bench.record.transaction() as session:
        _, files = await read_draft(session, draft_id)
        root = data_root(session)
    library = await changing.look_over(bench)
    assert root is not None  # noqa: S101 - `look_over` read the library there
    wanted = await asyncio.to_thread(on_what_is_in_use, DataRepo(root), files, library.in_use)
    passed = await changing.checked(bench, library, wanted, tidy=True)
    if not passed.passed:
        raise changing.ChecksFailedError(passed.problems)
    # The packages it needs change files of the project too
    differ = changing.differences(library, passed.tree)
    texts = {path: None if content is None else content.decode() for path, content in differ.items()}
    return UseDraft(draft_id=draft_id, files=texts, scripts=passed.scripts)


def on_what_is_in_use(repo: DataRepo, files: Sequence[LibraryDraftFile], in_use: Tree) -> Mapping[str, bytes | None]:
    """What each file would hold: the draft's, put on what is in use now. `DraftOutdatedError` when it can't be. Blocking."""
    made_on = repo.contents([each.made_on for each in files if each.made_on is not None])
    return {each.path: _put(each, in_use.get(each.path), made_on) for each in files}


def _put(file: LibraryDraftFile, now: bytes | None, made_on: Mapping[str, bytes]) -> bytes | None:
    wanted = None if file.content is None else file.content.encode()
    if wanted == now or file.made_on == (None if now is None else blob_id(now)):
        return wanted
    # Without all three, there is nothing to put together: one side made it, or took it away
    base = None if file.made_on is None else made_on.get(file.made_on)
    both = None if base is None or now is None or wanted is None else merged(base, now, wanted)
    if both is None:
        raise DraftOutdatedError(file.path)
    return both
