"""Jess's client and the sandbox's service, on a port of this machine, with a stand-in for bubblewrap."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from pydantic import HttpUrl

from jess.sandbox.client import Program, Sandbox
from jess.settings import SandboxSettings
from jess_sandbox.places import Places
from jess_sandbox.service import Service
from tests.fake_bubblewrap import command_in


class Running:
    def __init__(self, service: Service, port: int, token_file: Path) -> None:
        self.service, self.port = service, port
        self.settings = SandboxSettings(url=HttpUrl(f"http://127.0.0.1:{port}"), token_file=token_file)
        self.jess = Sandbox(self.settings)


@asynccontextmanager
async def running_sandbox(
    folder: Path,
    proxy: tuple[str, int] = ("127.0.0.1", 9),
    authority: Path | None = None,
    home: tuple[str, int] = ("127.0.0.1", 9),
) -> AsyncIterator[Running]:
    """`proxy`: what is in the place of `egress`, `home`: of `egress-home`. By default nothing answers there. `authority`: whom runs trust."""
    work = folder / "the run é"
    work.mkdir()
    token_file = folder / "token"
    token_file.write_text("shared\n")
    proxies = {"direct": proxy, "home": home}
    service = Service(token_file, Places(2), command_in(work, authority), lease_seconds=10, proxies=proxies)
    server = await service.listen("127.0.0.1", 0)
    yield Running(service, server.sockets[0].getsockname()[1], token_file)
    server.close()
    await service.end_all()


def python(code: str, **changes: object) -> Program:
    return Program(("python3", "-c", code), **changes)  # type: ignore[arg-type]
