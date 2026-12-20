from pathlib import Path

import pytest
from httpx2 import ASGITransport, AsyncClient, Response

from jess.api.main import create_app
from jess.api.web_app import IMMUTABLE, REVALIDATE
from jess.settings import JessSettings, WebSettings

PAGE = "<!doctype html><div id=root></div>"


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    """A built app, beside a file it must never serve."""
    (tmp_path / "secret.txt").write_text("outside")
    dist = tmp_path / "dist é"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(PAGE)
    (dist / "sw.js").write_text("// service worker")
    (dist / "assets" / "index-Abc123.js").write_text("// app")
    return dist


async def get(dist: Path, method: str, path: str) -> Response:
    loaded = JessSettings.load()
    settings = loaded.model_copy(update={"web": WebSettings(dist=dist, address=loaded.web.address)})
    app = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.request(method, path)
    await app.state.database.close()
    return response


@pytest.mark.parametrize(
    ("method", "path", "body", "cache"),
    [
        ("GET", "/", PAGE, REVALIDATE),
        ("GET", "/items/0199", PAGE, REVALIDATE),  # an app address
        ("GET", "/assets/index-Abc123.js", "// app", IMMUTABLE),
        ("GET", "/sw.js", "// service worker", REVALIDATE),
        ("HEAD", "/somewhere", "", REVALIDATE),
    ],
)
async def test_serves_the_app(dist: Path, method: str, path: str, body: str, cache: str) -> None:
    response = await get(dist, method, path)
    assert (response.status_code, response.text, response.headers["cache-control"]) == (200, body, cache)


async def test_the_page_loads_nothing_from_another_server(dist: Path) -> None:
    response = await get(dist, "GET", "/")
    assert "default-src 'self'" in response.headers["content-security-policy"]


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/unknown"),
        ("POST", "/api/unknown"),
        ("GET", "/api"),
        ("GET", "/assets/index-Old456.js"),  # a previous version's file
        ("GET", "/%2e%2e/secret.txt"),
    ],
)
async def test_unknown_files_and_api_addresses_are_404(dist: Path, method: str, path: str) -> None:
    response = await get(dist, method, path)
    assert (response.status_code, response.json()) == (404, {"detail": "Not Found"})


async def test_api_routes_win(dist: Path) -> None:
    response = await get(dist, "GET", "/health")
    assert response.json()["status"] == "ok"


def test_refuses_to_start_without_a_built_app(tmp_path: Path) -> None:
    loaded = JessSettings.load()
    settings = loaded.model_copy(update={"web": WebSettings(dist=tmp_path, address=loaded.web.address)})
    with pytest.raises(RuntimeError, match=r"web\.dist"):
        create_app(settings)


def test_refuses_to_start_without_jess_address() -> None:
    settings = JessSettings.load().model_copy(update={"web": WebSettings()})
    with pytest.raises(RuntimeError, match=r"web\.address"):
        create_app(settings)


@pytest.mark.parametrize(
    "address", ["https://jess.example.ts.net/app", "https://jess.example.ts.net?x=1", "https://a:b@jess.example.ts.net"]
)
def test_jess_address_is_an_origin_only(address: str) -> None:
    with pytest.raises(ValueError, match="origin only"):
        WebSettings.model_validate({"address": address})
