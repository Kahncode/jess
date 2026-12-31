"""What a model is told of a part of your own: your words, and where it is kept; or the skill it follows."""

import json
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.marks import places
from jess.commands.brain.page import Page
from jess.commands.brain.pages import read_content
from jess.commands.routines.found import found_before
from jess.commands.routines.keeping import page_to_keep_on
from jess.commands.runs.leases import HeldRun
from jess.db.routine_models import RoutineRunPart

if TYPE_CHECKING:
    # Its model is found through the commands
    from jess.outside.gate import Gate


async def what_to_do(session: AsyncSession, shown: RoutineRunPart) -> str:
    if shown.skill is not None:
        return f'# The part "{shown.name}"\n\n{skill_words(shown.skill, shown.settings)}'
    said = f'# The part "{shown.name}"\n\nWhat the user wants, in their words:\n\n{shown.words}'
    if shown.template_id is None:
        return f"{said}\n\nIt isn't kept on a page."
    if (path := await page_to_keep_on(session, shown)) is None:
        return f"{said}\n\nThe page it was kept on is gone. Say so in one sentence."
    marked = places(Page.read(await read_content(session, path) or b""))
    if not marked:
        return f"{said}\n\nKeep what comes out of it with `routine_keep`, as one line, without a `place`."
    listed = "\n".join(f"- {name}" for name in marked)
    return f"{said}\n\nKeep what comes out of it with `routine_keep`, each in the `place` it fits:\n\n{listed}"


def skill_words(skill: str, settings: dict[str, Any] | None) -> str:
    given = f", with these settings:\n\n{json.dumps(settings, ensure_ascii=False)}" if settings else "."
    return f"The user wants you to follow the skill `{skill}`{given}"


async def told_before(held: HeldRun, gate: Gate, shown: RoutineRunPart) -> str | None:
    """What the parts before it found, as JSON, the words from outside marked or held back as any tool's. None: nothing."""
    from jess.tools.loaded import loaded_in, record_sources  # noqa: PLC0415 - the tools use the commands

    async with held.record.transaction() as session:
        found = await found_before(session, shown.run_id, shown.position)
    if not found.parts:
        return None
    loaded = loaded_in(found)
    told = await gate.answer(found, loaded.items, loaded.whole)
    loaded.untrusted |= told.untrusted
    async with held.record.transaction() as session:
        await record_sources(session, held.id, loaded)
    return json.dumps(told.content["parts"], ensure_ascii=False)


async def what_it_did(held: HeldRun, gate: Gate, run_id: UUID) -> str:
    """Of a part that is tried again: what it did and said the first time, so that it does only what is left."""
    from jess.commands.looking_back.material import Did, Said, Step, read_run  # noqa: PLC0415 - it uses the skills
    from jess.outside.sources import Whose, declare  # noqa: PLC0415 - as above

    declare(Did, Whose.YOURS)
    for each in (Said, Step):
        declare(each, Whose.ROW)
    async with held.record.transaction() as session:
        did = await read_run(session, run_id)
    told = await gate.answer(did, ())
    return (
        "# You did this part before\n\nA script broke then, and the user said to try it again. Run it again with what it"
        " was given: it goes on from where it was. Then finish the part, and don't do again what is done below.\n\n"
        f"{json.dumps(told.content, ensure_ascii=False)}"
    )
