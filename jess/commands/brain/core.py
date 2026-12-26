"""The core facts page as every run reads it, in the stable part of its prompt (features §16b, tech §4.5)."""

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.files import BrainUnavailableError
from jess.commands.brain.page import Page
from jess.commands.brain.paths import CORE_FACTS
from jess.commands.brain.recorded import brain_files, in_files
from shared.core.logging import get_logger

HEADING = "# What you know about the user"


async def core_facts(session: AsyncSession) -> str | None:
    """Under their heading; empty: nothing is written yet. None: the brain can't be read now, and the run goes on."""
    try:
        files = brain_files(session)
        content = await in_files(lambda: files.read(CORE_FACTS))
    except BrainUnavailableError as error:
        get_logger().warning("The core facts could not be read", error=str(error))
        return None
    text = Page.read(content or b"").text.encode("utf-8", "surrogateescape").decode("utf-8", "replace").strip()
    return f"{HEADING}\n\n{text}" if text else ""
