"""The core facts page as every run reads it, in the stable part of its prompt (features §16b, tech §4.5)."""

import re

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.files import BrainUnavailableError
from jess.commands.brain.known import split_fact
from jess.commands.brain.page import Page
from jess.commands.brain.paths import CORE_FACTS
from jess.commands.brain.recorded import brain_files, in_files
from shared.core.logging import get_logger

HEADING = "# What you know about the user"
_BULLET = re.compile(r"^[-*+][ \t]+")


async def core_facts(session: AsyncSession) -> str | None:
    """Under their heading; empty: nothing is written yet. None: the brain can't be read now, and the run goes on."""
    if (page := await _core_page(session)) is None:
        return None
    text = page.text.strip()
    return f"{HEADING}\n\n{text}" if text else ""


async def core_lines(session: AsyncSession) -> tuple[str, ...] | None:
    """Each fact on its own, without how it is known. None: the brain can't be read now."""
    if (page := await _core_page(session)) is None:
        return None
    lines = (split_fact(_BULLET.sub("", line))[0] for line in page.written)
    return tuple(dict.fromkeys(each for each in lines if each))


async def _core_page(session: AsyncSession) -> Page | None:
    try:
        files = brain_files(session)
        content = await in_files(lambda: files.read(CORE_FACTS))
    except BrainUnavailableError as error:
        get_logger().warning("The core facts could not be read", error=str(error))
        return None
    # As the API shows them, what isn't UTF-8 is `\ufffd`
    return Page.of((content or b"").decode("utf-8", "replace"))
