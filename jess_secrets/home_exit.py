"""
The home route's Tailscale container, `home-exit` (tech §5.5), as `secrets` drives it.

They share a folder in memory and no network. `secrets` writes your key there, then the computer you chose, and
deploy/home-exit/start.sh takes each and says what Tailscale answers. The key is in nothing else: no vault, log or error.

Starting and stopping the containers is the host's: it is asked by a file in the vault's folder, as for going back to a
time (`approvals`). It leaves another there when it couldn't: the key is then deleted, as is one that nothing took in time.
"""

import asyncio
import json
import os
import re
import stat
import time
from collections.abc import Mapping
from contextlib import suppress
from ipaddress import IPv4Address, IPv6Address
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid7

from fastapi import FastAPI, status
from pydantic import BaseModel, Field, ValidationError

from jess_secrets.approvals import write_whole
from jess_secrets.errors import InvalidValueError, NoAnswerError
from jess_secrets.fields import Fields, NewHomeKey
from jess_secrets.vault import Vault
from shared.home_contract import ChooseComputer, HomeComputer, HomeExit, JoinProblem, OpenHomeKey
from shared.secrets_contract import OpenedField

HOST_FILE = "home-route.json"
# Written by the host, empty (jess_host/home_route/request.py)
FAILED_FILE = "home-route.failed"
TAG = "tag:jess-exit"
_FORMAT = 1
_KEY = re.compile(r"tskey-auth-[A-Za-z0-9_-]{1,200}")
# `home-exit` writes every few seconds
_FRESH_SECONDS = 60
# As long as the host may take, with an update to wait for and an image to download (jess_host/home_route/unit.py)
_KEY_SECONDS = 60 * 60
_LOOK_SECONDS = 60
_MOST_BYTES = 8 * 1024 * 1024


class _Device(BaseModel):
    """What is read of a device in `tailscale status --json`. The rest is ignored."""

    host_name: str = Field(default="", alias="HostName")
    dns_name: str = Field(default="", alias="DNSName")
    addresses: list[IPv4Address | IPv6Address] | None = Field(default=None, alias="TailscaleIPs")
    tags: list[str] | None = Field(default=None, alias="Tags")
    # It offers to be an exit node, and your tailnet allows it
    offers: bool = Field(default=False, alias="ExitNodeOption")
    used: bool = Field(default=False, alias="ExitNode")

    @property
    def address(self) -> IPv4Address | None:
        return next((each for each in self.addresses or () if isinstance(each, IPv4Address)), None)

    @property
    def domain(self) -> str:
        return self.dns_name.rstrip(".").lower()

    @property
    def name(self) -> str:
        given = self.domain.partition(".")[0] or self.host_name
        return "".join(each for each in given if each.isprintable())[:253] or str(self.address)


class _Tailscale(BaseModel):
    """What Tailscale said last, once `home-exit` is in your tailnet."""

    state: str = Field(alias="BackendState")
    own: _Device = Field(alias="Self")
    # Read one by one: a device it can't read hides no other
    peers: Mapping[str, Any] | None = Field(default=None, alias="Peer")

    @property
    def joined(self) -> bool:
        return self.state == "Running" and TAG in (self.own.tags or ())

    def devices(self) -> list[_Device]:
        found: list[_Device] = []
        for each in (self.peers or {}).values():
            try:
                found.append(_Device.model_validate(each))
            except ValidationError:
                continue
        return found


class HomeExitDesk:
    def __init__(self, vault: Vault, folder: Path | None, origin: str | None) -> None:
        self.vault = vault
        self._folder = folder
        self._server = (urlsplit(origin).hostname if origin else None) or ""

    def join(self, value: str) -> UUID:
        """Hand the key over, then have the containers started. The id is of nothing: nothing is kept."""
        key = value.strip()
        if not _KEY.fullmatch(key):
            raise InvalidValueError
        self._failed.unlink(missing_ok=True)
        self._write("key", key)
        self._ask_host(on=True)
        return uuid7()

    def choose(self, address: IPv4Address) -> None:
        if address not in {each.address for each in self.view().computers}:
            raise InvalidValueError
        self._write("choice", str(address))

    def leave(self) -> None:
        """Have the containers stopped and forgotten, and take back what they haven't used."""
        if self._folder is not None and self._folder.is_dir():
            for path in self._folder.iterdir():
                path.unlink(missing_ok=True)
        self._ask_host(on=False)

    async def watch(self) -> None:
        """Until cancelled. A key that can't be used goes, also with nobody looking."""
        while True:
            await asyncio.sleep(_LOOK_SECONDS)
            with suppress(OSError):
                await asyncio.to_thread(self.view)

    def view(self) -> HomeExit:
        said = self._said()
        self._give_up(running=said is not None)
        joining = self._read("key") is not None
        if said is None or not said.joined:
            problem = None if joining else self._problem()
            return HomeExit(running=said is not None, joining=joining, problem=problem)
        devices = said.devices()
        computers = [
            HomeComputer(address=each.address, name=each.name) for each in devices if each.offers and each.address
        ]
        waiting = self._waiting()
        used = next((each for each in devices if each.used), None)
        return HomeExit(
            running=True,
            joining=joining,
            joined=True,
            computers=sorted(computers, key=lambda each: (each.name, each.address)),
            chosen=waiting or (used.address if used else None),
            on=waiting is None and used is not None and used.offers and self._read("answered", fresh=True) is not None,
            server=next((each.address for each in devices if self._server and each.domain == self._server), None),
        )

    @property
    def _failed(self) -> Path:
        return self.vault.path.with_name(FAILED_FILE)

    def _give_up(self, *, running: bool) -> None:
        """Delete a key that nothing will use, and say so. While `home-exit` runs, it takes the key without the host."""
        if self._folder is None:
            return
        key = self._folder / "key"
        try:
            age = time.time() - key.lstat().st_mtime
        except OSError:
            return
        if age > _KEY_SECONDS or (not running and os.path.lexists(self._failed)):
            key.unlink(missing_ok=True)
            self._write("problem", JoinProblem.NOT_STARTED)

    def _said(self) -> _Tailscale | None:
        content = self._read("status.json", fresh=True)
        try:
            return None if content is None else _Tailscale.model_validate(json.loads(content))
        except ValueError:
            return None

    def _problem(self) -> JoinProblem | None:
        try:
            return JoinProblem((self._read("problem") or b"").decode().strip())
        except ValueError:
            return None

    def _waiting(self) -> IPv4Address | None:
        """A choice that `home-exit` hasn't taken yet."""
        try:
            return IPv4Address((self._read("choice") or b"").decode().strip())
        except ValueError:
            return None

    def _read(self, name: str, *, fresh: bool = False) -> bytes | None:
        """None without the file, or when it is too old. The other container writes there: only a plain file is read."""
        if self._folder is None:
            return None
        try:
            descriptor = os.open(self._folder / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            return None
        with os.fdopen(descriptor, "rb") as file:
            about = os.fstat(descriptor)
            if not stat.S_ISREG(about.st_mode) or (fresh and time.time() - about.st_mtime > _FRESH_SECONDS):
                return None
            return file.read(_MOST_BYTES)

    def _write(self, name: str, content: str) -> None:
        if self._folder is None or not self._folder.is_dir():
            raise NoAnswerError
        write_whole(self._folder / name, content)

    def _ask_host(self, *, on: bool) -> None:
        write_whole(self.vault.path.with_name(HOST_FILE), json.dumps({"format": _FORMAT, "on": on}))


def add_home_exit(app: FastAPI, fields: Fields, desk: HomeExitDesk) -> HomeExitDesk:
    @app.post("/home-exit/fields", status_code=status.HTTP_201_CREATED)
    async def open_home_key(body: OpenHomeKey) -> OpenedField:
        return fields.open(NewHomeKey(body.user))

    @app.get("/home-exit")
    def home_exit() -> HomeExit:
        desk.vault.check_open()
        return desk.view()

    @app.put("/home-exit/computer", status_code=status.HTTP_204_NO_CONTENT)
    def choose(body: ChooseComputer) -> None:
        desk.vault.check_open()
        desk.choose(body.address)

    @app.delete("/home-exit", status_code=status.HTTP_204_NO_CONTENT)
    def leave() -> None:
        desk.vault.check_open()
        desk.leave()

    return desk
