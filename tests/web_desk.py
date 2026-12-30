"""
An invented web, behind an invented `egress`: pages by address, and search engines that answer or refuse.

A chat's desk with the real `secrets`, the sandbox's service and the programs it runs, but for the search's: that one
asks the engines' own hosts for JSON, in the place of the library that reads their pages.
"""

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pytest
from pydantic import SecretStr

from jess.db.database import Database
from jess.settings import JessSettings
from jess.web import in_sandbox, outing
from jess.web.engines import ENGINES
from jess_secrets.api import Proxy
from jess_secrets.crypto import new_key
from jess_secrets.egress.keys import TOKENS_KEY
from jess_secrets.key_file import write_key
from tests import model_desk
from tests.chat_desk import ChatDesk, chat_desk
from tests.fake_openrouter import Reply, calls
from tests.home_desk import FakeHomeExit, fake_home_exit
from tests.sandbox_desk import running_sandbox
from tests.secrets_service import service

_SEARCH = f"""
import json, sys, urllib.parse, urllib.request
query, seconds, names, found = sys.argv[1], int(sys.argv[2]), sys.argv[3:], {{}}
for name in names:
    try:
        asked = "http://" + {ENGINES!r}[name] + "/?" + urllib.parse.urlencode({{"q": query}})
        found[name] = json.loads(urllib.request.urlopen(asked, timeout=seconds).read())
    except OSError:
        found[name] = None
print(json.dumps(found))
"""


@dataclass(frozen=True)
class Page:
    body: str | bytes = ""
    status: int = 200
    kind: str = "text/html; charset=utf-8"
    location: str | None = None


@dataclass
class Web:
    pages: dict[str, Page] = field(default_factory=dict)
    # What every engine that answers finds: address, title, excerpt
    results: list[tuple[str, str, str]] = field(default_factory=list)
    refusing: set[str] = field(default_factory=set)
    # Every address asked for, the searches apart: by engine, what was looked for
    opened: list[str] = field(default_factory=list)
    searched: list[tuple[str, str]] = field(default_factory=list)
    heads: list[bytes] = field(default_factory=list)

    async def answer(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        head = await reader.readuntil(b"\r\n\r\n")
        self.heads.append(head)
        page = self._found(head.split(b" ")[1].decode())
        body = page.body.encode() if isinstance(page.body, str) else page.body
        location = f"location: {page.location}\r\n" if page.location else ""
        said = f"HTTP/1.1 {page.status} -\r\ncontent-type: {page.kind}\r\ncontent-length: {len(body)}\r\n{location}\r\n"
        writer.write(said.encode() + body)
        await writer.drain()
        writer.close()

    def _found(self, address: str) -> Page:
        asked = urlsplit(address)
        engine = {host: name for name, host in ENGINES.items()}.get(asked.hostname or "")
        if engine is None:
            self.opened.append(address)
            return self.pages.get(address, Page("Not here", 404))
        self.searched.append((engine, parse_qs(asked.query)["q"][0]))
        if engine in self.refusing:
            return Page("Are you a robot?", 429)
        return Page(json.dumps([dict(zip(("address", "title", "text"), each, strict=True)) for each in self.results]))


@dataclass
class WebDesk:
    chat: ChatDesk
    # As it answers the server, and as it answers your home
    web: Web
    from_home: Web
    home: FakeHomeExit

    async def ask(self, question: str, *steps: Reply | Callable[[str], Reply], then: Reply, says: str = "") -> Any:  # noqa: ANN401
        """You ask in a new chat, or with `says` other words; Jess has this question researched, in these steps."""
        self.chat.outside.answers = [calls("web_research", question=question), *steps, then]
        return await self.chat.talk(says or question)

    def told_researcher(self, number: int = 1) -> dict[str, Any]:
        """A request of the researcher's model: the first is the second there is, after the chat's own."""
        return self.chat.asked(number)


def reports(answer: str, *claims: tuple[str, str, str]) -> Reply:
    """What the researcher ends with. A claim: what it says, its page, the page's words."""
    made = [dict(zip(("says", "address", "words"), each, strict=True)) for each in claims]
    return calls("final_result", answer=answer, claims=made)


@asynccontextmanager
async def web_desk(
    settings: JessSettings, database: Database, user: UUID, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[WebDesk]:
    web, from_home, key = Web(), Web(), folder / TOKENS_KEY
    write_key(key, new_key())
    proxy = Proxy(SecretStr("the-proxy-s-credential"), key)
    monkeypatch.setattr(model_desk, "service", lambda vault, outside: service(vault, outside, proxy=proxy))
    programs = {"search": _SEARCH, "read_page": in_sandbox.program("read_page")}
    monkeypatch.setattr(outing, "program", programs.__getitem__)
    servers = [await asyncio.start_server(each.answer, "127.0.0.1", 0) for each in (web, from_home)]
    egress, egress_home = (("127.0.0.1", each.sockets[0].getsockname()[1]) for each in servers)
    async with (
        servers[0],
        servers[1],
        running_sandbox(folder, egress, home=egress_home) as sandbox,
        chat_desk(settings, database, user, folder) as chat,
    ):
        ours = settings.model_copy(update={"sandbox": sandbox.settings})
        monkeypatch.setattr(outing, "get_settings", lambda: ours)
        yield WebDesk(chat, web, from_home, fake_home_exit(monkeypatch))
