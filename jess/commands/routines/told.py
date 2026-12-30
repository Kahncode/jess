"""What a model is told of a part of your own: your words, and where it is kept; or the skill it follows."""

import json
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.marks import places
from jess.commands.brain.page import Page
from jess.commands.brain.pages import read_content
from jess.commands.routines.keeping import page_to_keep_on
from jess.db.routine_models import RoutineRunPart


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
