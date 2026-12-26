"""The `brain` container's program: when its index is built, and what its one address lets through. GBrain is a fake."""

import json
import threading
from collections.abc import Iterator
from dataclasses import dataclass, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import override

import httpx2
import pytest

from jess.data_repo import Area, DataRepo
from jess_brain.door import Door
from jess_brain.gbrain import GBrain, GBrainError
from jess_brain.jess import Jess, Wanted
from jess_brain.keeper import Keeper
from jess_brain.places import Places


class FakeJess(Jess):
    says: Wanted | None = Wanted("cedar/finder", ready=True)
    numbers: int | None = 3

    @override
    def wanted(self) -> Wanted | None:
        return self.says

    @override
    def size(self, model: str) -> int | None:
        return self.numbers


class FakeGBrain(GBrain):
    def __init__(self, places: Places) -> None:
        super().__init__(places)
        self.index = places.index
        self.built: list[tuple[str | None, int | None]] = []
        self.on, self.fails, self.stays = False, False, True

    @override
    def build(self, model: str | None, size: int | None) -> str:
        assert list(self.index.iterdir()) == []
        if self.fails:
            raise GBrainError
        self.built.append((model, size))
        (self.index / "pages").mkdir()
        return "gbrain_token"

    @override
    def start(self) -> None:
        self.on = self.stays

    @property
    @override
    def running(self) -> bool:
        return self.on

    @override
    def stop(self) -> None:
        self.on = False


@dataclass
class Container:
    places: Places
    jess: FakeJess
    gbrain: FakeGBrain
    now: float = 0

    def __post_init__(self) -> None:
        self.start()

    def start(self) -> None:
        self.keeper = Keeper(self.places, self.jess, self.gbrain, lambda: self.now)

    def passes(self, seconds: int) -> None:
        for _ in range(seconds):
            self.keeper.step()
            self.now += 1


def _add_page(places: Places) -> None:
    (places.pages / "lighthouse.md").write_text("# Lighthouse\n")
    DataRepo(places.data).commit(Area.BRAIN, "add a page")


@pytest.fixture
def container(tmp_path: Path) -> Container:
    root = tmp_path / "srv jess é"
    places = Places(
        data=root / "data", index=root / "index", home=root / "home", token_file=root / "token", door_host="127.0.0.1"
    )
    DataRepo(places.data).create()
    _add_page(places)
    places.index.mkdir()
    places.token_file.write_text("shared\n")
    return Container(places, FakeJess(places), FakeGBrain(places))


def test_the_index_is_built_once_for_each_model_and_again_when_it_is_gone(container: Container) -> None:
    container.passes(30)
    container.start()  # restarted, on the index it has
    container.gbrain.on = False
    container.passes(30)
    assert container.gbrain.built == [("cedar/finder", 3)]
    assert container.keeper.serving is not None

    container.jess.says, container.jess.numbers = Wanted("cedar/seeker", ready=True), 4
    container.passes(30)
    container.jess.says = Wanted(None, ready=False)
    container.passes(30)
    assert container.gbrain.built[1:] == [("cedar/seeker", 4), (None, None)]

    container.gbrain.stop()
    for path in container.places.index.iterdir():
        path.rmdir() if path.is_dir() else path.unlink()
    container.start()
    container.passes(30)
    assert container.gbrain.built[3:] == [(None, None)]


def test_a_brain_without_a_page_waits_for_the_first_one_and_is_healthy_meanwhile(container: Container) -> None:
    (container.places.pages / "lighthouse.md").unlink()
    DataRepo(container.places.data).commit(Area.BRAIN, "delete the page")
    container.gbrain.fails = True  # as GBrain does on a folder no commit holds a file of
    container.passes(60)
    assert container.keeper.healthy

    container.gbrain.fails = False
    _add_page(container.places)
    container.passes(10)
    assert container.keeper.serving is not None


def test_the_index_there_is_stays_while_jess_or_the_new_model_does_not_answer(container: Container) -> None:
    container.passes(10)
    for says, numbers in (
        (None, 3),
        (Wanted("cedar/seeker", ready=False), 3),
        (Wanted("cedar/seeker", ready=True), None),
    ):
        container.jess.says, container.jess.numbers = says, numbers
        container.passes(20)
        assert container.gbrain.running
    assert len(container.gbrain.built) == 1
    assert container.keeper.healthy


def test_without_an_index_a_model_that_cannot_be_called_leaves_the_words(container: Container) -> None:
    container.jess.says = Wanted("cedar/finder", ready=False)
    container.passes(10)
    assert container.gbrain.built == [(None, None)]
    container.jess.says = Wanted("cedar/finder", ready=True)
    container.passes(10)
    assert container.gbrain.built[1:] == [("cedar/finder", 3)]


def test_an_index_gbrain_cannot_run_on_is_built_again_and_the_container_is_unhealthy_meanwhile(
    container: Container,
) -> None:
    container.passes(10)
    container.gbrain.on = container.gbrain.stays = False
    container.now += 100  # it ran for a while: a stop, not a failure
    container.passes(60)
    assert len(container.gbrain.built) == 2
    assert not container.keeper.healthy
    container.gbrain.stays = True
    container.passes(400)
    assert container.keeper.healthy


class _GBrainAnswers(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["content-length"]))
        said = json.dumps({"token": self.headers["authorization"], "path": self.path, "body": body.decode()}).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(said)))
        self.end_headers()
        self.wfile.write(said)

    @override
    def log_message(self, format: str, *args: object) -> None: ...


@pytest.fixture
def door(container: Container) -> Iterator[str]:
    behind = ThreadingHTTPServer(("127.0.0.1", 0), _GBrainAnswers)
    places = replace(container.places, door_port=0, gbrain_port=behind.server_address[1])
    door = Door(places, container.keeper)
    for server in (behind, door):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{door.server_address[1]}"
    for server in (behind, door):
        server.shutdown()
        server.server_close()


def test_only_jess_gets_to_gbrain_and_only_to_its_search(container: Container, door: str) -> None:
    shared = {"authorization": "Bearer shared"}
    assert httpx2.get(f"{door}/health").status_code == 200
    assert httpx2.post(f"{door}/mcp", headers=shared, content=b"?").status_code == 503  # not built yet
    container.passes(5)

    answer = httpx2.post(f"{door}/mcp", headers=shared, content=b"?")
    assert answer.json() == {"token": "Bearer gbrain_token", "path": "/mcp", "body": "?"}
    assert answer.headers["x-jess-searched-by"] == "meaning"
    assert httpx2.post(f"{door}/mcp", headers={"authorization": "Bearer other"}, content=b"?").status_code == 401
    assert httpx2.post(f"{door}/mcp", headers=shared, content=b"?" * 70_000).status_code == 413
    assert httpx2.get(f"{door}/admin", headers=shared).status_code == 404
    assert httpx2.post(f"{door}/register", headers=shared, content=b"?").status_code == 404
