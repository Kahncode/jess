"""A theme's theme.json (tech §1.19, D61): validated at upload, and the assistant's name and icon wherever they show."""

import asyncio
import json
import struct
import uuid
import zlib
from pathlib import Path

import pytest
from httpx2 import ASGITransport, AsyncClient

from jess.api.main import create_app
from jess.assistant import assistant_name
from jess.commands import Actor, execute
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.settings import DataSettings, JessSettings, WebSettings
from tests.conftest import ADDRESS, ScratchDatabase, write_headers

CSS = b"body { color: #222 }"
SVG = b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"
JESS_MANIFEST = {"name": "Jess", "short_name": "Jess", "icons": [{"src": "/icons/icon-512.png"}]}


def png(width: int, height: int) -> bytes:
    """A PNG's signature and header, enough for its size to be read."""
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    chunk = b"IHDR" + header
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + chunk + struct.pack(">I", zlib.crc32(chunk))


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return tmp_path / "dätä folder"


@pytest.fixture
def settings(migrated_database: ScratchDatabase, data: Path, tmp_path: Path) -> JessSettings:
    dist = tmp_path / "dist é"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html>")
    (dist / "manifest.webmanifest").write_text(json.dumps(JESS_MANIFEST))
    loaded = migrated_database.settings()
    web = WebSettings(dist=dist, address=loaded.web.address)
    return loaded.model_copy(update={"data": DataSettings(root=data), "web": web})


async def _put(api: AsyncClient, name: str, content: bytes) -> int:
    return (await api.put(f"/api/theme/draft/{name}", content=content, headers=write_headers())).status_code


async def _jarvis(api: AsyncClient) -> None:
    files = {"theme.css": CSS, "jarvis.svg": SVG, "icon.png": png(512, 512)}
    theme_json = json.dumps({"name": "Jarvis", "logo": "jarvis.svg", "icon": "icon.png"}).encode()
    assert [await _put(api, name, content) for name, content in {**files, "theme.json": theme_json}.items()] == [
        200
    ] * 4
    assert (await api.post("/api/theme/keep", headers=write_headers())).status_code == 200


async def test_a_kept_theme_json_names_the_assistant_and_gives_the_app_its_icon(api: AsyncClient) -> None:
    await _jarvis(api)

    theme = (await api.get("/api/theme")).json()
    manifest = await api.get("/api/manifest.webmanifest")

    assert theme["live"]["theme_json"] == {"name": "Jarvis", "logo": "jarvis.svg", "icon": "icon.png"}
    assert manifest.json()["name"] == manifest.json()["short_name"] == "Jarvis"
    [icon] = manifest.json()["icons"]
    assert icon["sizes"] == "512x512"
    assert icon["src"].startswith("/api/theme/live/icon.png?v=")
    assert (await api.get(icon["src"])).content == png(512, 512)
    # Shown only as an image: opened as a document, the SVG is sandboxed and runs nothing
    logo = await api.get("/api/theme/live/jarvis.svg")
    assert logo.headers["content-type"] == "image/svg+xml"
    assert "sandbox" in logo.headers["content-security-policy"]


async def test_the_assistant_is_jess_with_the_theme_off_and_before_sign_in(
    api: AsyncClient, settings: JessSettings, database: Database, user_id: uuid.UUID
) -> None:
    await _jarvis(api)
    app = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url=ADDRESS) as anonymous:
        before_sign_in = (await anonymous.get("/api/manifest.webmanifest")).json()
    await app.state.database.close()
    async with database.transaction(user_id=user_id) as session:
        on = await assistant_name(session, settings.data.root)
        await execute(session, ChangeSettings(theme_enabled=False), actor=Actor.YOU)
        off = await assistant_name(session, settings.data.root)

    assert before_sign_in == JESS_MANIFEST
    assert (on, off) == ("Jarvis", "Jess")
    assert (await api.get("/api/manifest.webmanifest")).json() == JESS_MANIFEST


@pytest.mark.parametrize(
    ("theme_json", "reason"),
    [
        ({"name": "Jarvis", "colour": "red"}, "has no colour"),
        ({"name": "J" * 25}, "1 to 24 characters"),
        ({"name": "<b>Jarvis</b>"}, "plain text"),
        ({"name": "Jar\nvis"}, "plain text"),
        ({"name": ""}, "1 to 24 characters"),
        ({"logo": "missing.png"}, "isn't in the theme"),
        ({"logo": "../theme.css"}, "isn't the name of a file"),
        ({"logo": "sub/logo.png"}, "isn't the name of a file"),
        ({"logo": "theme.css"}, "SVG, PNG or WebP"),
        ({"icon": "small.png"}, "square PNG of at least 512 px"),
        ({"icon": "wide.png"}, "square PNG of at least 512 px"),
        ({"icon": "logo.webp"}, "square PNG of at least 512 px"),
        (["Jarvis"], "theme.json"),
    ],
)
async def test_a_theme_json_that_does_not_hold_is_refused_with_why(
    api: AsyncClient, data: Path, theme_json: object, reason: str
) -> None:
    others = {"theme.css": CSS, "small.png": png(256, 256), "wide.png": png(1024, 512)}
    others["logo.webp"] = b"RIFF\x10\x00\x00\x00WEBPVP8 " + bytes(20)
    for name, content in others.items():
        await _put(api, name, content)

    refused = await api.put(
        "/api/theme/draft/theme.json", content=json.dumps(theme_json).encode(), headers=write_headers()
    )

    assert refused.status_code == 422
    assert refused.json()["error"] == "theme_json"
    assert reason in refused.json()["detail"]
    assert not await asyncio.to_thread((data / "theme" / "draft" / "theme.json").exists)


async def test_a_file_theme_json_uses_stays_what_it_needs_to_be(api: AsyncClient) -> None:
    await _put(api, "icon.png", png(512, 512))
    await _put(api, "theme.json", b'{"icon": "icon.png"}')

    removed = await api.delete("/api/theme/draft/icon.png", headers=write_headers())
    replaced = await _put(api, "icon.png", png(100, 100))

    assert removed.status_code == 409
    assert replaced == 422
    assert (await api.get("/api/theme/draft/icon.png")).content == png(512, 512)
    assert await _put(api, "notes.json", b"{}") == 415
