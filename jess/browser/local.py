"""
Chromium in the sandbox (tech §1.6, §5.5): one run of a program, whose way out starts at the action's site alone.

What a page needs from elsewhere is allowed as it asks, by `hosts`, and `secrets` adds it to the run's list. Cancelling
the block is Stop: the run's processes are gone at once, and its profile with them.
"""

import asyncio
import base64
import contextlib
import json
from collections.abc import AsyncIterator, Collection, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import Any

from pydantic import BaseModel, ValidationError

from jess.browser.hosts import Is, open_at_first, what_is
from jess.browser.in_sandbox import LIMITS, command
from jess.browser.interface import BrowserGoneError, Page, StepFailedError
from jess.commands.refused import CommandError
from jess.commands.runs.leases import HeldRun
from jess.commands.workspaces.way_out import way_out
from jess.db.fencing import RunStoppedError
from jess.sandbox.client import Ended, Program
from jess.sandbox.running import run_program
from shared.core.logging import get_logger
from shared.effect_contract import Claim
from shared.egress_contract import Reach, StartEgress
from shared.sandbox_frames import Reason

_STARTS_WITHIN, _STEP_WITHIN, _ENDS_WITHIN = 120, 60, 20
# The proxy uses what it was told for a second (deploy/egress/config.yaml)
_PROXY_KNOWS_AFTER = 1.1
UPLOADS, DOWNLOADS = "uploads/", "downloads/"
_PROBLEMS = {
    "no_answer": "This page didn't answer",
    "cannot": "This can't be done with this control, as the page is now. Read the page again",
    "no_control": "The page has no such control now. Read it again",
}


class _Said(BaseModel):
    """A line of the program, which the page may have taken over."""

    id: int | None = None
    ready: bool = False
    page: Page | None = None
    picture: str | None = None
    problem: str | None = None
    asks: str | None = None
    whole: bool = True
    key: str = ""


class LocalBrowser:
    def __init__(self, held: HeldRun, sites: Collection[str]) -> None:
        self._held, self._sites, self._parts = held, sites, set[str]()
        self._to_say: asyncio.Queue[bytes | None] = asyncio.Queue()
        self._waiting: dict[int, asyncio.Future[_Said]] = {}
        self._ready: asyncio.Future[_Said] = asyncio.get_running_loop().create_future()
        self._allowing = set[asyncio.Task[None]]()
        self._number = 0
        self._running: asyncio.Task[Ended] | None = None

    async def open(self, address: str) -> Page:
        return await self._page("open", address=address)

    async def read(self) -> Page:
        return await self._page("read")

    async def click(self, control: int) -> Page:
        return await self._page("click", control=control)

    async def type(self, control: int, text: str) -> Page:
        return await self._page("type", control=control, text=text)

    async def choose(self, control: int, option: str) -> Page:
        return await self._page("choose", control=control, option=option)

    async def attach(self, control: int, files: Sequence[str]) -> Page:
        return await self._page("attach", control=control, files=list(files))

    async def picture(self) -> bytes:
        said = await self._step("picture")
        try:
            return base64.b64decode(said.picture or "", validate=True)
        except ValueError:
            raise BrowserGoneError from None

    async def close(self) -> dict[str, bytes]:
        assert self._running is not None  # noqa: S101 - it was started
        self._to_say.put_nowait(None)
        try:
            async with asyncio.timeout(_ENDS_WITHIN):
                ended = await asyncio.shield(self._running)
        except TimeoutError:
            raise BrowserGoneError from None
        if ended.reason is not Reason.FINISHED or ended.exit_code != 0:
            raise BrowserGoneError
        return {name: content for name, content in ended.files.items() if name.startswith(DOWNLOADS)}

    async def _page(self, do: str, **about: Any) -> Page:  # noqa: ANN401 - a step's own
        if (page := (await self._step(do, **about)).page) is None:
            raise BrowserGoneError
        return page

    async def _step(self, do: str, **about: Any) -> _Said:  # noqa: ANN401
        self._number += 1
        answer = self._waiting[self._number] = asyncio.get_running_loop().create_future()
        self._to_say.put_nowait(json.dumps({"id": self._number, "do": do, **about}).encode())
        said = await self._answered(answer, _STEP_WITHIN)
        if said.problem is not None:
            raise StepFailedError(_PROBLEMS.get(said.problem, _PROBLEMS["cannot"]))
        return said

    async def _answered(self, answer: asyncio.Future[_Said], seconds: float) -> _Said:
        """Or the end of the program, whatever ended it: nobody waits for an answer that won't come."""
        assert self._running is not None  # noqa: S101 - it was started
        await asyncio.wait({answer, self._running}, timeout=seconds, return_when=asyncio.FIRST_COMPLETED)
        if answer.done():
            return answer.result()
        if self._running.done():
            ended = self._running.result()  # raises what kept it from starting
            get_logger().warning("The browser stopped", reason=ended.reason, code=ended.exit_code)
        raise BrowserGoneError

    async def start(self, going: Program) -> None:
        self._running = asyncio.create_task(
            run_program(going, for_chat=self._held.for_chat, on_message=self._heard, says=self._lines())
        )
        await self._answered(self._ready, _STARTS_WITHIN)

    async def stop(self) -> None:
        """Its processes are gone when it returns, or about to be: the connection they live by is closed."""
        for each in self._allowing:
            each.cancel()
        if self._running is not None:
            self._running.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._running

    async def _lines(self) -> AsyncIterator[bytes]:
        while (line := await self._to_say.get()) is not None:
            yield line
        yield b'{"do": "close"}'

    async def _heard(self, line: bytes) -> bytes | None:
        try:
            said = _Said.model_validate_json(line)
        except ValidationError:
            return None
        if said.asks is not None:
            return self._what_is(said.asks, said.key, whole=said.whole)
        waiting = self._ready if said.ready else self._waiting.pop(said.id or 0, None)
        if waiting is not None and not waiting.done():
            waiting.set_result(said)
        return None

    def _what_is(self, host: str, key: str, *, whole: bool) -> bytes | None:
        """The answer, or None: it follows once the proxy knows the host, and holds up no other meanwhile."""
        found = what_is(host, self._sites, len(self._parts), whole=whole)
        if found is not Is.PART:
            return _is(key, found)
        self._parts.add(host)
        allowing = asyncio.create_task(self._allow(host, key))
        self._allowing.add(allowing)
        allowing.add_done_callback(self._allowing.discard)
        return None

    async def _allow(self, host: str, key: str) -> None:
        try:
            await self._held.client.widen_egress(self._held.lease(), [host])
        except (CommandError, RunStoppedError) as error:
            # The page goes without it
            get_logger().warning("A part of a page can't be allowed", error=type(error).__name__)
            self._to_say.put_nowait(_is(key, Is.NO))
            return
        await asyncio.sleep(_PROXY_KNOWS_AFTER)
        self._to_say.put_nowait(_is(key, Is.PART))


def _is(key: str, found: Is) -> bytes:
    return json.dumps({"key": key, "is": found}).encode()


@asynccontextmanager
async def local_browser(
    held: HeldRun, sites: Collection[str], uploads: Mapping[str, bytes], effect: Claim
) -> AsyncIterator[LocalBrowser]:
    """
    For one approved effect: `secrets` gives the way out only for a yes that wasn't used, and once.

    `uploads`: by name, the only files a page can be given. It sees the last part of each, which is theirs alone.
    """
    user = held.record.user_id
    assert user is not None  # noqa: S101 - a run is someone's
    hosts, domains = open_at_first(sites)
    asked = StartEgress(
        user=user,
        lease=held.lease(),
        reach=Reach.NAMED,
        jess_tools=True,
        hosts=hosts,
        domains=domains,
        effect=effect,
    )
    browser = LocalBrowser(held, sites)
    async with way_out(held, asked) as out:
        files = {f"{UPLOADS}{name.rpartition('/')[2]}": content for name, content in uploads.items()}
        going = Program(command(), files, limits=LIMITS, way_out=out.token, browser=True)
        try:
            await browser.start(going)
            yield browser
        finally:
            await browser.stop()
