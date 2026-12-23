"""
The assistant's name and look as its user sees them (features §23, tech §1.19, D61).

The live theme's `theme.json` while the theme is on, else Jess's own. `assistant_name` is the one place the backend
takes the name from: the web app's manifest now, and Web Push titles and the prompts once they are built.
"""

import asyncio
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.settings import read_settings
from jess.theme import ThemeFolder
from jess.theme_json import DEFAULT_NAME, ThemeJson


async def live_theme_json(session: AsyncSession, data: Path | None) -> ThemeJson:
    """The live theme's `theme.json` while the theme is on; empty, so all Jess's own, otherwise."""
    if data is None or not (await read_settings(session)).theme_enabled:
        return ThemeJson()
    return await asyncio.to_thread(ThemeFolder.under(data).theme_json, "live")


async def assistant_name(session: AsyncSession, data: Path | None) -> str:
    """The assistant's name, for the signed-in user of the session's transaction."""
    return (await live_theme_json(session, data)).name or DEFAULT_NAME
