"""
The built web app (`web/dist`), served by the API in the image (docs/guides/frontend.md, Serving).

Hashed files under `/assets/` are cached for a year; every other file, the page first, is revalidated at each use, so a
new version shows at the next load. An address no route matches gets the page, where the app's router takes over, except
under `/api`, which stays the API's: an unknown API address is a 404, as without the app.
"""

from pathlib import Path, PurePosixPath

from fastapi import FastAPI, HTTPException
from starlette.responses import FileResponse
from starlette.types import ASGIApp, Receive, Scope, Send

API_PREFIX = "/api"
IMMUTABLE = "public, max-age=31536000, immutable"
REVALIDATE = "no-cache"
# The page loads nothing from another server: its scripts, styles, fonts, images and requests are all Jess's own
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


def serve_web_app(app: FastAPI, dist: Path) -> None:
    """Answer what the API's routes don't with the app. Called after every route is added."""
    app.router.default = WebApp(dist, fallback=app.router.default)


class WebApp:
    def __init__(self, dist: Path, fallback: ASGIApp) -> None:
        self.index = dist / "index.html"
        if not self.index.is_file():
            msg = f"web.dist must be the built web app, with an index.html: {dist}"
            raise RuntimeError(msg)
        # Listed once, at startup: an address is looked up here, never joined to a path on disk
        self.files = {f"/{path.relative_to(dist).as_posix()}": path for path in dist.rglob("*") if path.is_file()}
        self.fallback = fallback

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path: str = scope.get("path", "")
        if scope["type"] != "http" or scope["method"] not in {"GET", "HEAD"} or _is_api(path):
            await self.fallback(scope, receive, send)
            return
        await self._response(path)(scope, receive, send)

    def _response(self, path: str) -> FileResponse:
        file = self.files.get(path)
        if file is None:
            # A missing file, such as an old version's script, is a 404: the page in its place would break the app
            if "." in PurePosixPath(path).name:
                raise HTTPException(status_code=404)
            file = self.index
        hashed = path.startswith("/assets/") and file != self.index
        headers = {"Cache-Control": IMMUTABLE if hashed else REVALIDATE}
        if file.suffix == ".html":
            headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        return FileResponse(file, headers=headers)


def _is_api(path: str) -> bool:
    return path == API_PREFIX or path.startswith(f"{API_PREFIX}/")
