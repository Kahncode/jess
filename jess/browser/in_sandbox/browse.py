"""
The browser of one action on a website, in the sandbox (tech §5.5): Jess says each step, and gets the page as it is then.

Each line of the run's channel is JSON. From Jess: a step, `{"id", "do", …}`, or what an address may be,
`{"key", "is"}`. From here: the step's page or what went wrong, by its `id`, or `{"asks", "whole", "key"}` on an address.

Chromium's own sandbox needs namespaces, which a run can't make, so it is off: what holds a page is the run itself
(docs/research/sandbox-spikes.md). Nobody believes more of what is said here than of the page.
"""

import asyncio
import base64
import json
import os
import re
import socket
from contextlib import suppress
from enum import StrEnum
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from playwright.async_api import Dialog, Download, ElementHandle, Error, Frame, Page, Request, Route, async_playwright

CHROMIUM = os.environ.get("JESS_CHROMIUM", "/usr/bin/chromium-headless-shell")
FONTS = os.environ.get("JESS_FONTS", "/usr/local/lib/jess-sandbox/fonts.conf")
_LINE = 1024 * 1024
_TEXT, _CONTROLS, _NAME, _OPTIONS = 20_000, 150, 200, 60
_LOADS_MS, _QUIET_MS, _ACTS_MS = 20_000, 2_500, 8_000
_PORTS = {"https": 443, "http": 80}
_READS = {"GET", "HEAD", "OPTIONS"}
_FOUND = (
    "a[href], button, input:not([type=hidden]), select, textarea, summary, [contenteditable=true], [role=button],"
    " [role=link], [role=checkbox], [role=radio], [role=tab], [role=option], [role=combobox]"
)
_DESCRIBED = """(each) => {
  const tag = each.tagName.toLowerCase(), type = (each.type || "").toLowerCase(), role = each.getAttribute("role");
  const kind = tag === "select" ? "choice" : type === "file" ? "file"
    : ["checkbox", "radio"].includes(type) ? type : ["submit", "button", "image", "reset"].includes(type) ? "button"
    : tag === "input" || tag === "textarea" || each.isContentEditable ? "text" : tag === "a" ? "link" : role || "button";
  const label = [...(each.labels || [])].map((one) => {
    const own = one.cloneNode(true);
    own.querySelectorAll("select, textarea").forEach((inner) => inner.remove());
    return own.textContent;
  }).join(" ");
  const said = each.getAttribute("aria-label") || label || each.placeholder || (kind === "button" && each.value)
    || each.innerText || each.title || each.alt || each.name || "";
  return {
    kind, name: said, needed: !!each.required, off: !!each.disabled,
    value: type === "password" ? "" : ["checkbox", "radio"].includes(type) ? String(each.checked)
      : tag === "select" ? [...each.selectedOptions].map((one) => one.label).join(", ") : kind === "text" ? each.value || "" : "",
    options: tag === "select" ? [...each.options].map((one) => one.label) : [],
  };
}"""


class CantError(Exception):
    """A step that wasn't done: its code, for Jess."""


class Cannot(StrEnum):
    DO = "cannot"
    FIND = "no_control"


class Browsing:
    def __init__(self, channel: socket.socket) -> None:
        self._channel = channel
        self._page: Page | None = None
        self._controls: list[ElementHandle] = []
        # By address, as Jess said: `site`, `part` or `no`
        self._is: dict[str, asyncio.Future[str]] = {}
        self._refused: set[str] = set()
        self._said: list[str] = []
        self._saved: list[str] = []
        self._saving: set[asyncio.Task[None]] = set()
        self._sent = 0

    async def serve(self) -> None:
        reader, self._writer = await asyncio.open_connection(sock=self._channel, limit=_LINE)
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(
                executable_path=CHROMIUM,
                chromium_sandbox=False,
                env={**os.environ, "FONTCONFIG_FILE": FONTS},
                proxy={"server": os.environ["HTTPS_PROXY"]},
                args=["--disable-gpu", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"],
            )
            # The proxy answers every connection, and checks the sites' own certificates: what it shows here is its own
            context = await browser.new_context(
                ignore_https_errors=True, service_workers="block", accept_downloads=True, locale="en-GB"
            )
            context.set_default_timeout(_ACTS_MS)
            await context.route("**/*", self._may_go)
            context.on("page", self._opened)
            context.on("requestfailed", self._failed)
            await context.new_page()
            self._say(ready=True)
            steps: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
            hearing = asyncio.create_task(self._hear(reader, steps))
            while (step := await steps.get()).get("do") != "close":
                self._say(id=step["id"], **await self._done(step))
            hearing.cancel()
            if self._saving:
                await asyncio.wait(self._saving, timeout=10)
            await browser.close()

    async def _hear(self, reader: asyncio.StreamReader, steps: asyncio.Queue[dict[str, Any]]) -> None:
        while line := await reader.readline():
            said = json.loads(line)
            if "is" in said:
                self._is[said["key"]].set_result(said["is"])
            else:
                steps.put_nowait(said)
        steps.put_nowait({"do": "close"})

    def _say(self, **said: object) -> None:
        self._writer.write(json.dumps(said).encode() + b"\n")

    async def _done(self, step: dict[str, Any]) -> dict[str, object]:
        try:
            if step["do"] == "picture":
                taken = await self._there.screenshot(type="jpeg", quality=60)
                return {"picture": base64.b64encode(taken).decode()}
            await self._act(step)
            await self._settle()
            return {"page": await self._read()}
        except CantError as error:
            return {"problem": str(error)}
        except Error:
            return {"problem": "no_answer" if step["do"] == "open" else "cannot"}

    async def _act(self, step: dict[str, Any]) -> None:
        do = step["do"]
        if do == "open":
            await self._there.goto(step["address"], wait_until="load", timeout=_LOADS_MS)
            return
        if do == "read":
            return
        control = self._control(step["control"])
        if do == "click":
            await control.click()
        elif do == "type":
            await control.fill(step["text"])
        elif do == "attach":
            await control.set_input_files([Path("uploads", Path(name).name) for name in step["files"]])
        elif do == "choose":
            await self._choose(control, step["option"])

    async def _choose(self, control: ElementHandle, option: str) -> None:
        kind = (await control.evaluate(_DESCRIBED))["kind"]
        if kind == "choice":
            await control.select_option(label=option)
        elif kind in {"checkbox", "radio"}:
            await control.set_checked(option != "off")
        else:
            raise CantError(Cannot.DO)

    def _control(self, number: int) -> ElementHandle:
        if not 1 <= number <= len(self._controls):
            raise CantError(Cannot.FIND)
        return self._controls[number - 1]

    @property
    def _there(self) -> Page:
        assert self._page is not None  # noqa: S101 - one is opened first
        return self._page

    async def _settle(self) -> None:
        """Until what the step started has come, or long enough for most."""
        with suppress(Error):
            await self._there.wait_for_load_state("load", timeout=_LOADS_MS)
        with suppress(Error):
            await self._there.wait_for_load_state("networkidle", timeout=_QUIET_MS)
        # A redirect isn't asked about first: the proxy refuses what isn't the site's, and here it isn't read either
        host = _host(self._there.url)
        if host is not None and await self._ask(host, whole=True) != "site":
            self._refused.add(host)
            await self._there.goto("about:blank")

    async def _read(self) -> dict[str, object]:
        """The page's words and controls, those of its parts that are the site's too. Another's are never read."""
        self._controls, shown, texts = [], [], []
        for frame in self._there.frames:
            if not await self._is_the_site_s(frame):
                continue
            with suppress(Error):
                texts.append(await frame.evaluate("() => document.body ? document.body.innerText : ''"))
                for each in await frame.query_selector_all(_FOUND):
                    if len(self._controls) == _CONTROLS:
                        break
                    told = await each.evaluate(_DESCRIBED)
                    if told["off"] or not (told["kind"] == "file" or await each.is_visible()):
                        continue
                    self._controls.append(each)
                    shown.append(_control_of(len(self._controls), told))
        said, self._said = self._said, []
        return {
            "address": self._there.url,
            "title": (await self._there.title())[:_NAME],
            "text": "\n\n".join(filter(None, texts))[:_TEXT],
            "controls": shown,
            "said": said[:10],
            "refused": sorted(self._refused)[:50],
            "saved": self._saved,
            "sent": self._sent,
        }

    async def _is_the_site_s(self, frame: Frame) -> bool:
        if frame == self._there.main_frame:
            return True
        host = _host(frame.url)
        # One without an address is its page's own
        return host is None or await self._ask(host, whole=True) == "site"

    async def _may_go(self, route: Route, request: Request) -> None:
        host = _host(request.url)
        whole = request.method not in _READS or _is_a_whole_page(request)
        if host is None:
            await route.abort()
            return
        if await self._ask(host, whole=whole) not in ({"site"} if whole else {"site", "part"}):
            self._refused.add(host)
            await route.abort("blockedbyclient")
            return
        if request.method not in _READS:
            self._sent += 1
        with suppress(Error):
            await route.continue_()

    async def _ask(self, host: str, *, whole: bool) -> str:
        """What the address is to the action: its own site, a part its pages need, or neither. Jess decides, once."""
        key = f"{host} {whole}"
        if key not in self._is:
            self._is[key] = asyncio.get_running_loop().create_future()
            self._say(asks=host, whole=whole, key=key)
        return await asyncio.shield(self._is[key])

    def _failed(self, request: Request) -> None:
        """A redirect the proxy refused, among others."""
        if (host := _host(request.url)) and request.redirected_from is not None:
            self._refused.add(host)

    def _opened(self, page: Page) -> None:
        self._page = page
        page.on("dialog", self._answer)
        page.on("download", self._save)
        page.on("close", self._closed)

    def _closed(self, page: Page) -> None:
        if page is self._page and (others := page.context.pages):
            self._page = others[-1]

    async def _answer(self, dialog: Dialog) -> None:
        self._said.append(dialog.message[:500])
        with suppress(Error):
            await (dialog.dismiss() if dialog.type == "prompt" else dialog.accept())

    def _save(self, download: Download) -> None:
        name = f"{len(self._saving) + 1}-" + re.sub(r"[^\w.() -]+", "_", download.suggested_filename)[-100:]

        async def save() -> None:
            with suppress(Error, OSError):
                await download.save_as(Path("downloads", name))
                self._saved.append(name)

        self._saving.add(asyncio.create_task(save()))


def _control_of(number: int, told: dict[str, Any]) -> dict[str, object]:
    options = [str(each)[:_NAME] for each in told["options"][:_OPTIONS]]
    words = {name: " ".join(str(told[name]).split())[:_NAME] for name in ("kind", "name", "value")}
    return {"control": number, **words, "options": options, "needed": told["needed"]}


def _is_a_whole_page(request: Request) -> bool:
    if not request.is_navigation_request():
        return False
    try:
        return request.frame.parent_frame is None
    except Error:
        # A new window's first page has no frame yet
        return True


def _host(address: str) -> str | None:
    """As the proxy names it: with its port, unless it is HTTPS's own. None: it is no address of the web."""
    found = urlsplit(address)
    if found.scheme not in _PORTS or not found.hostname:
        return None
    port = found.port or _PORTS[found.scheme]
    return found.hostname if port == _PORTS["https"] else f"{found.hostname}:{port}"


if __name__ == "__main__":
    asyncio.run(Browsing(socket.socket(fileno=int(os.environ["JESS_CHANNEL"]))).serve())
