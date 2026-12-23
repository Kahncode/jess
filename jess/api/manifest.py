"""
`/api/manifest.webmanifest`: the installed app's name and icon (features §23, tech §1.19, D61).

Jess's own manifest is the built app's (`manifest.webmanifest` in `web.dist`, from `web/vite.config.ts`). To a signed-in
session whose theme is on, the live theme's name and icon replace Jess's; to anyone else, and before sign-in, it is
Jess's own. Without a built app (development, where Vite serves the app) there is no manifest.
"""

import asyncio
import json
from http import HTTPStatus
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from starlette.responses import JSONResponse

from jess.api.guard import public
from jess.api.sessions import SESSION_COOKIE, signed_in_user
from jess.assistant import live_theme_json
from jess.db.database import Database
from jess.db.pause import JessIsUpdatingError
from jess.theme import ThemeFolder
from jess.theme_json import ThemeJson, png_size

MANIFEST = "manifest.webmanifest"

router = APIRouter(tags=["web app"])


async def _theme_json(request: Request) -> ThemeJson:
    """The live theme's `theme.json` for the request's signed-in session; empty, so Jess's own, for any other."""
    database: Database = request.app.state.database
    try:
        async with database.transaction() as session:
            user_id = await signed_in_user(session, request.cookies.get(SESSION_COOKIE))
        if user_id is None:
            return ThemeJson()
        async with database.transaction(user_id=user_id) as session:
            return await live_theme_json(session, request.app.state.settings.data.root)
    except JessIsUpdatingError:
        # During an update: Jess's own, which is never wrong for long
        return ThemeJson()


def _themed(manifest: dict[str, Any], theme: ThemeJson, data: Path | None) -> dict[str, Any]:
    if theme.name is not None:
        manifest |= {"name": theme.name, "short_name": theme.name}
    folder = ThemeFolder.under(data)
    kept = folder.kept()
    if theme.icon is not None and kept is not None:
        width, height = png_size(folder.path("live", theme.icon).read_bytes()) or (0, 0)
        version = int(kept.kept_at.timestamp())
        src = f"/api/theme/live/{theme.icon}?v={version}"
        manifest["icons"] = [{"src": src, "sizes": f"{width}x{height}", "type": "image/png", "purpose": "any"}]
    return manifest


@router.get(
    "/manifest.webmanifest",
    response_class=JSONResponse,
    responses={HTTPStatus.NOT_FOUND: {"description": "No built app"}},
)
@public
async def get_manifest(request: Request) -> JSONResponse:
    """The web app's manifest, with the live theme's name and icon for a signed-in session."""
    settings = request.app.state.settings
    path = None if settings.web.dist is None else settings.web.dist / MANIFEST
    if path is None or not await asyncio.to_thread(path.is_file):
        raise HTTPException(HTTPStatus.NOT_FOUND, "No built app, so no manifest")
    manifest: dict[str, Any] = json.loads(await asyncio.to_thread(path.read_text, encoding="utf-8"))
    theme = await _theme_json(request)
    if theme.name is not None or theme.icon is not None:
        manifest = await asyncio.to_thread(_themed, manifest, theme, settings.data.root)
    return JSONResponse(
        manifest,
        media_type="application/manifest+json",
        headers={"Cache-Control": "private, no-cache", "Vary": "Cookie"},
    )
