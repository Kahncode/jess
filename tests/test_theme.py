"""The user's theme (tech §1.19): files of the draft, Keep, and serving them to a signed-in session only."""

import asyncio
import shutil
import subprocess
from pathlib import Path

import pytest
from httpx2 import ASGITransport, AsyncClient

from jess.api.main import create_app
from jess.data_repo import DataRepo
from jess.settings import DataSettings, JessSettings
from jess.theme import BadNameError, ThemeFolder
from tests.conftest import ADDRESS, ScratchDatabase, write_headers

CSS = b":root { --accent: #3f6b4f; } body { background: url(paper.webp); }"
WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8 " + bytes(20)


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return tmp_path / "dätä folder"


@pytest.fixture
def settings(migrated_database: ScratchDatabase, data: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data)})


async def _put(api: AsyncClient, name: str, content: bytes) -> int:
    return (await api.put(f"/api/theme/draft/{name}", content=content, headers=write_headers())).status_code


async def test_a_kept_theme_is_live_on_and_in_activity(api: AsyncClient, data: Path) -> None:
    assert [await _put(api, "theme.css", CSS), await _put(api, "paper.webp", WEBP)] == [200, 200]

    kept = await api.post("/api/theme/keep", headers=write_headers())
    again = await api.post("/api/theme/keep", headers=write_headers())

    assert kept.json()["summary"] == "Kept your theme and turned it on"
    assert again.json()["summary"] == "Kept your theme"
    assert [file["name"] for file in kept.json()["value"]["live"]["files"]] == ["theme.css", "paper.webp"]
    assert (await api.get("/api/settings")).json()["theme_enabled"] is True
    activity = (await api.get("/api/activity")).json()
    assert {kept.json()["change_set_id"], again.json()["change_set_id"]} <= {e["id"] for e in activity["entries"]}
    served = await api.get("/api/theme/live/theme.css")
    assert served.content == CSS
    assert served.headers["content-type"] == "text/css; charset=utf-8"
    assert served.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in served.headers["content-security-policy"]
    # One commit, though two uploads came before it and the second Keep changed nothing
    log = ["git", "-C", str(data), "log", "--format=%s", "--name-only"]
    history = await asyncio.to_thread(subprocess.run, log, check=True, capture_output=True, encoding="utf-8")
    assert history.stdout.split() == [
        *("theme:", "keep", "the", "theme"),
        *("theme/draft/paper.webp", "theme/draft/theme.css", "theme/live/paper.webp", "theme/live/theme.css"),
        *("data:", "start", "the", "history"),
    ]


async def test_the_draft_changes_nothing_live_until_kept(api: AsyncClient) -> None:
    await _put(api, "theme.css", CSS)
    await api.post("/api/theme/keep", headers=write_headers())

    await _put(api, "theme.css", b"body { display: none }")
    removed = await api.delete("/api/theme/draft/paper.webp", headers=write_headers())

    assert removed.status_code == 404
    assert (await api.get("/api/theme/live/theme.css")).content == CSS
    assert (await api.get("/api/theme/draft/theme.css")).content == b"body { display: none }"


@pytest.mark.parametrize(
    ("name", "content", "status"),
    [
        ("%2E%2E", CSS, 422),
        (".hidden.css", CSS, 422),
        ("..%2Ftheme.css", CSS, 404),  # never one segment: no route has it
        ("%2E%2E%2Fescape.css", CSS, 404),
        ("index.html", b"<script>alert(1)</script>", 415),
        ("app.js", b"alert(1)", 415),
        ("logo.svg", b"<html><script>alert(1)</script>", 415),
        ("photo.png", b"<html><script>alert(1)</script>", 415),
        ("big.css", b"a" * (5 * 1024 * 1024 + 1), 413),
    ],
)
async def test_what_is_not_a_themes_file_is_refused(
    api: AsyncClient, data: Path, name: str, content: bytes, status: int
) -> None:
    assert await _put(api, name, content) == status
    written = await asyncio.to_thread(lambda: [path for path in data.parent.rglob("*") if path.is_file()])
    assert not written


async def test_the_theme_has_a_limit_in_total(api: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("jess.theme.TOTAL_LIMIT", len(CSS) + len(WEBP) - 1)
    await _put(api, "theme.css", CSS)
    assert await _put(api, "paper.webp", WEBP) == 413
    # Replacing a file counts it once
    assert await _put(api, "theme.css", CSS) == 200


async def test_theme_files_need_a_session(api: AsyncClient, settings: JessSettings) -> None:
    await _put(api, "theme.css", CSS)
    app = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url=ADDRESS) as anonymous:
        answers = [await anonymous.get(f"/api/theme/{folder}/theme.css") for folder in ("draft", "live")]
    await app.state.database.close()
    assert [answer.status_code for answer in answers] == [401, 401]


@pytest.mark.parametrize("name", ["../escape.css", "..\\escape.css", "/escape.css", "sub/theme.css", "", "x" * 101])
def test_a_name_never_reaches_outside_the_folder(data: Path, name: str) -> None:
    folder = ThemeFolder.under(data)
    with pytest.raises(BadNameError):
        folder.add(name, CSS)
    with pytest.raises(BadNameError):
        folder.path("live", name)


@pytest.mark.parametrize("failing", ["copy", "rename", "commit"])
def test_a_failed_keep_leaves_the_old_theme_live(data: Path, monkeypatch: pytest.MonkeyPatch, failing: str) -> None:
    folder = ThemeFolder.under(data)
    folder.add("theme.css", CSS)
    folder.keep()
    folder.add("theme.css", b"body { display: none }")
    original_rename = Path.rename

    def disk_full(*_: object, **__: object) -> None:
        msg = "disk full"
        raise OSError(msg)

    def rename_failing_on_the_copy(self: Path, target: Path) -> Path:
        if self.name == ".keeping":
            disk_full()
        return original_rename(self, target)

    if failing == "copy":
        monkeypatch.setattr(shutil, "copyfile", disk_full)
    elif failing == "commit":
        monkeypatch.setattr(DataRepo, "commit", disk_full)
    else:
        monkeypatch.setattr(Path, "rename", rename_failing_on_the_copy)

    with pytest.raises(OSError, match="disk full"):
        folder.keep()
    assert folder.path("live", "theme.css").read_bytes() == CSS
